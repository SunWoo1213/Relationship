from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest

from app.db.session import session_scope
from app.er.types import JudgeUnavailable
from app.jobs import store, work
from app.jobs.__main__ import main
from tests.job_helpers import (
    JobTitleExtractor,
    add_events,
    claim,
    claimed,
    create_account,
    create_person,
    delete_account,
    rows,
)

pytestmark = pytest.mark.dbtest


@pytest.fixture
def account(db_engine):
    rows("DELETE FROM jobs")
    rows("DELETE FROM worker_heartbeat")
    rows("DELETE FROM turns")
    user_id = f"cli-{uuid.uuid4().hex[:12]}"
    create_account(user_id)
    yield user_id
    delete_account(user_id)


@pytest.fixture
def dead_job(account, monkeypatch):
    def timeout():
        raise JudgeUnavailable("timeout")

    person_id = create_person(account)
    add_events(person_id, 5)
    rows("UPDATE jobs SET attempt = :a WHERE person_id = :p", a=store.MAX_ATTEMPTS - 1, p=person_id)
    monkeypatch.setattr(work, "extractor_from_env", lambda: JobTitleExtractor(timeout))
    job = claimed()
    work.run(job, session_scope)
    monkeypatch.setattr(work, "extractor_from_env", lambda: JobTitleExtractor())
    return job


def run(capsys, *argv):
    code = main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def test_status_of_an_empty_queue_with_no_worker(account, capsys):
    assert run(capsys, "status") == (
        0,
        {
            "worker_seen_seconds_ago": None,
            "jobs": {"queued": 0, "running": 0, "done": 0, "dead": 0},
            "waiting_for_notice": 0,
            "longest_wait_seconds": None,
            "dead": [],
            "turns": {
                "queued": 0,
                "running": 0,
                "past_lease": 0,
                "longest_wait_seconds": None,
                "failed_last_day": {},
            },
        },
    )


def test_status_shows_waiting_stuck_and_failed_messages(account, capsys):
    others = [f"cli-{uuid.uuid4().hex[:12]}" for _ in range(2)]
    create_account(others[0])
    create_account(others[1], notice_version=None)

    def add_turn(user_id, status, ago, error=None):
        rows(
            "INSERT INTO turns"
            " (user_id, request_key, kind, status, lease_until, error_code, received_at, queued_at, finished_at)"
            " VALUES (:u, gen_random_uuid(), 'chat', :s, CASE WHEN :s = 'running' THEN now() - interval '1 second' END,"
            " :e, now() - :ago, now() - :ago, CASE WHEN :s = 'failed' THEN now() - :ago END)",
            u=user_id,
            s=status,
            e=error,
            ago=ago,
        )

    try:
        add_turn(account, "running", timedelta(seconds=200))
        add_turn(account, "queued", timedelta(seconds=100))
        add_turn(others[0], "queued", timedelta(seconds=50))
        add_turn(others[1], "queued", timedelta(seconds=900))
        for error, ago in [("busy", 1), ("ai_unavailable", 2), ("ai_unavailable", 3), ("gave_up", 25)]:
            add_turn(others[0], "failed", timedelta(hours=ago), error)
        _, shown = run(capsys, "status")
    finally:
        for user_id in others:
            delete_account(user_id)

    waited = shown["turns"].pop("longest_wait_seconds")
    assert 200 <= waited <= 205
    assert shown["turns"] == {
        "queued": 3,
        "running": 1,
        "past_lease": 1,
        "failed_last_day": {"ai_unavailable": 2, "busy": 1},
    }


def test_status_shows_the_backlog_the_worker_and_why_a_job_died(account, dead_job, capsys):
    waiting, not_agreed = create_person(account), f"cli-{uuid.uuid4().hex[:12]}"
    add_events(waiting, 5)
    rows("UPDATE jobs SET run_at = now() - interval '100 seconds' WHERE person_id = :p", p=waiting)
    create_account(not_agreed, notice_version=None)
    held = create_person(not_agreed)
    add_events(held, 5)
    rows("UPDATE jobs SET run_at = now() - interval '900 seconds' WHERE person_id = :p", p=held)
    rows("INSERT INTO worker_heartbeat (seen_at) VALUES (now() - interval '40 seconds')")
    try:
        _, shown = run(capsys, "status")
    finally:
        delete_account(not_agreed)

    assert 40 <= shown["worker_seen_seconds_ago"] <= 45
    assert shown["jobs"] == {"queued": 2, "running": 0, "done": 0, "dead": 1}
    assert shown["waiting_for_notice"] == 1
    assert 100 <= shown["longest_wait_seconds"] <= 105
    (dead,) = shown["dead"]
    assert dead.pop("finished_at")
    assert dead == {
        "id": dead_job.id,
        "kind": "promote",
        "attempt": 5,
        "ai_calls": 1,
        "last_error": "JudgeUnavailable: timeout",
    }


@pytest.mark.parametrize("name_it", [True, False])
def test_requeue_starts_a_dead_job_over(dead_job, capsys, name_it):
    ids = [str(dead_job.id)] if name_it else []

    assert run(capsys, "requeue", *ids) == (0, {"requeued": [dead_job.id], "not_dead": []})

    again = claimed()
    assert (again.person_id, again.attempt) == (dead_job.person_id, 1)
    work.run(again, session_scope)
    assert rows("SELECT status FROM jobs") == [("done",)]


def test_a_requeued_job_cannot_be_finished_by_the_old_attempt(dead_job, capsys):
    run(capsys, "requeue")
    claimed()

    with pytest.raises(store.JobLost), session_scope() as session:
        store.finish(session, store.ClaimedJob(dead_job.id, 1, "promote", dead_job.person_id))


def test_requeue_when_the_person_already_has_a_waiting_job_leaves_one(dead_job, capsys):
    add_events(dead_job.person_id, 1)

    assert run(capsys, "requeue")[0] == 0

    assert rows("SELECT status FROM jobs") == [("queued",)]


def test_requeue_says_which_numbers_were_not_dead_jobs(account, capsys):
    person_id = create_person(account)
    add_events(person_id, 5)
    ((waiting,),) = rows("SELECT id FROM jobs")

    assert run(capsys, "requeue", str(waiting), "999999999") == (
        1,
        {"requeued": [], "not_dead": [waiting, 999999999]},
    )
    assert claim() is not None
