from __future__ import annotations

import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from app.db.session import session_scope
from app.er.types import JudgeUnavailable
from app.jobs import store, work
from app.observability import JsonFormatter
from app.settings import ER_JUDGE_MAX_RETRIES, ER_JUDGE_TIMEOUT, MEMORY_PROMOTE_MAX_EVENTS, PRIVACY_NOTICE_VERSION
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

SECRET = "민수가 이혼했대"


@pytest.fixture
def account(db_engine):
    rows("DELETE FROM jobs")
    user_id = f"jobs-{uuid.uuid4().hex[:12]}"
    create_account(user_id)
    yield user_id
    delete_account(user_id)


@pytest.fixture
def person(account):
    return create_person(account)


@pytest.fixture
def answer_with(monkeypatch):
    def _use(extractor):
        monkeypatch.setattr(work, "extractor_from_env", lambda: extractor)
        return extractor

    return _use


def fail_with(error: Exception):
    def _raise():
        raise error

    return JobTitleExtractor(_raise)


def jobs_of(person_id, columns="status"):
    return rows(f"SELECT {columns} FROM jobs WHERE person_id = :p ORDER BY id", p=person_id)


def job_title(person_id):
    return rows("SELECT value FROM person_facts WHERE person_id = :p AND key = 'job'", p=person_id)


def skip_the_wait(person_id):
    rows("UPDATE jobs SET run_at = now() WHERE person_id = :p AND status = 'queued'", p=person_id)


def let_the_lease_run_out(job):
    rows("UPDATE jobs SET lease_until = now() - interval '1 second' WHERE id = :j", j=job.id)
    store.take_back_expired(session_scope)


def test_the_fifth_event_makes_one_job_and_the_sixth_makes_no_more(person):
    add_events(person, 4)
    assert jobs_of(person) == []
    add_events(person, 1)
    add_events(person, 1)
    assert jobs_of(person, "kind, status") == [("promote", "queued")]


@pytest.mark.parametrize("waiting", ["status = 'queued'", "kind = 'promote' AND status = 'queued'"])
def test_a_promotion_waits_only_once_on_the_database_before_and_after_0009(person, waiting):
    add_events(person, 5)
    with session_scope() as session:

        def run(sql):
            return session.execute(text(sql))

        run("DROP INDEX uq_jobs_promote_queued")
        run(f"CREATE UNIQUE INDEX uq_jobs_promote_queued ON jobs (person_id) WHERE {waiting}")
        store.add_promotion(session, person)
        dead = run(
            "INSERT INTO jobs (kind, person_id, status, last_error, finished_at)"
            f" VALUES ('promote', {person}, 'dead', 'x', now()) RETURNING id"
        ).scalar_one()
        assert store.requeue_dead(session, dead)
        assert run(f"SELECT status FROM jobs WHERE person_id = {person}").scalars().all() == ["queued"]
        session.rollback()


def test_promotion_saves_the_fact_and_asks_the_ai_with_no_transaction_open(person, answer_with):
    add_events(person, 5)
    open_transactions = []
    extractor = answer_with(
        JobTitleExtractor(
            lambda: open_transactions.extend(
                rows(
                    "SELECT pid FROM pg_stat_activity"
                    " WHERE datname = current_database() AND state LIKE 'idle in transaction%'"
                )
            )
        )
    )

    work.run(claimed(), session_scope)

    assert open_transactions == []
    assert job_title(person) == [("회사원",)]
    assert jobs_of(person, "status, attempt, ai_calls, last_error") == [("done", 1, 1, None)]
    assert rows("SELECT count(*) FROM events WHERE person_id = :p AND promoted_at IS NULL", p=person) == [(0,)]
    assert extractor.calls == 1


def test_a_fact_the_user_says_while_the_ai_answers_is_not_overwritten(person, answer_with):
    add_events(person, 5)

    def user_says_doctor():
        if extractor.calls == 1:
            rows("INSERT INTO person_facts (person_id, key, value, confidence) VALUES (:p, 'job', '의사', 1)", p=person)

    extractor = answer_with(JobTitleExtractor(user_says_doctor))

    work.run(claimed(), session_scope)

    assert job_title(person) == [("의사·회사원",)]
    assert jobs_of(person, "status, ai_calls") == [("done", 2)]


def test_an_ai_call_is_counted_and_the_lease_extended_before_the_call(person, answer_with):
    add_events(person, 5)
    job = claimed()
    rows("UPDATE jobs SET lease_until = now() + interval '1 second' WHERE id = :j", j=job.id)
    seen = []
    answer_with(
        JobTitleExtractor(
            lambda: seen.extend(jobs_of(person, "ai_calls, lease_until > now() + interval '80 seconds'"))
        )
    )

    work.run(job, session_scope)

    assert seen == [(1, True)]


def test_a_lease_outlives_the_longest_ai_call():
    assert store.LEASE_SECONDS >= ER_JUDGE_TIMEOUT * (ER_JUDGE_MAX_RETRIES + 2) + 20


def test_an_answer_that_keeps_going_stale_stops_after_a_fixed_number_of_calls(person, answer_with):
    add_events(person, 5)
    extractor = answer_with(
        JobTitleExtractor(
            lambda: rows(
                "INSERT INTO person_facts (person_id, key, value, confidence) VALUES (:p, 'hobby', :v, 1)"
                " ON CONFLICT (person_id, key) DO UPDATE SET value = excluded.value",
                p=person,
                v=str(extractor.calls),
            )
        )
    )

    work.run(claimed(), session_scope)

    assert extractor.calls == 20
    assert jobs_of(person, "status, ai_calls, last_error") == [("queued", 20, "TooManyAsks")]


def test_events_beyond_one_batch_queue_the_next_job(person, answer_with):
    add_events(person, MEMORY_PROMOTE_MAX_EVENTS + 5)
    answer_with(JobTitleExtractor())

    work.run(claimed(), session_scope)

    assert jobs_of(person, "status, attempt") == [("done", 1), ("queued", 0)]


def test_many_workers_never_take_the_same_job(account):
    people = [create_person(account) for _ in range(6)]
    for person_id in people:
        add_events(person_id, 5)

    with ThreadPoolExecutor(12) as pool:
        taken = [job.person_id for job in pool.map(lambda _: claim(), range(12)) if job is not None]

    assert sorted(taken) == people


def test_a_second_job_of_the_same_person_waits_for_the_first(person, answer_with):
    add_events(person, 5)
    first = claimed()
    add_events(person, 1)

    assert jobs_of(person) == [("running",), ("queued",)]
    assert claim() is None
    answer_with(JobTitleExtractor())
    work.run(first, session_scope)
    assert claimed().id != first.id


@pytest.mark.parametrize("briefing", ["'queued', NULL", "'running', now() + interval '1 minute'"])
def test_a_briefing_job_is_left_alone_and_does_not_hold_up_the_promotion_of_that_person(person, briefing):
    rows(
        "WITH s AS (INSERT INTO schedules (person_id, title, scheduled_at) VALUES (:p, '점심', now()) RETURNING id)"
        f" INSERT INTO jobs (kind, person_id, schedule_id, status, lease_until) SELECT 'briefing', :p, id, {briefing} FROM s",
        p=person,
    )
    assert claim() is None
    add_events(person, 5)
    assert claimed().kind == "promote"
    assert claim() is None


def test_an_attempt_that_lost_its_lease_writes_nothing(person, answer_with):
    add_events(person, 5)
    first = claimed()

    def another_worker_finishes_it():
        if extractor.calls == 1:
            let_the_lease_run_out(first)
            skip_the_wait(person)
            work.run(claimed(), session_scope)

    extractor = answer_with(JobTitleExtractor(another_worker_finishes_it))

    work.run(first, session_scope)

    assert job_title(person) == [("회사원",)]
    assert jobs_of(person, "status, attempt") == [("done", 2)]
    assert rows("SELECT count(*) FROM agent_traces WHERE session_id = :s", s=f"job:{first.id}") == [(1,)]


def test_a_failing_job_waits_longer_each_time_and_then_stops(person, answer_with):
    add_events(person, 5)
    answer_with(fail_with(JudgeUnavailable("timeout")))
    waits = []
    for _ in range(5):
        work.run(claimed(), session_scope)
        waits += jobs_of(person, "status, attempt, round(extract(epoch FROM run_at - now()) / 10)::int * 10")
        skip_the_wait(person)

    assert waits[:4] == [("queued", 1, 30), ("queued", 2, 60), ("queued", 3, 120), ("queued", 4, 240)]
    assert jobs_of(person, "status, attempt, ai_calls, last_error") == [
        ("dead", 5, 5, "JudgeUnavailable: timeout")
    ]
    assert claim() is None


@pytest.mark.parametrize("how", ["ai fails", "worker is killed"])
def test_a_new_event_during_a_failing_attempt_does_not_reset_the_retry(person, answer_with, how):
    add_events(person, 5)
    job = claimed()

    def new_event_then_fail():
        add_events(person, 1)
        assert jobs_of(person) == [("running",), ("queued",)]
        raise JudgeUnavailable("timeout")

    if how == "ai fails":
        answer_with(JobTitleExtractor(new_event_then_fail))
        work.run(job, session_scope)
        reason = "JudgeUnavailable: timeout"
    else:
        add_events(person, 1)
        let_the_lease_run_out(job)
        reason = "lease_expired"

    assert jobs_of(person, "id, status, attempt, last_error, run_at > now() + interval '25 seconds'") == [
        (job.id, "queued", 1, reason, True)
    ]


def test_a_new_event_during_the_last_attempt_still_gets_its_own_job(person, answer_with):
    add_events(person, 5)
    rows("UPDATE jobs SET attempt = 4 WHERE person_id = :p", p=person)

    def new_event_then_fail():
        add_events(person, 1)
        raise JudgeUnavailable("timeout")

    answer_with(JobTitleExtractor(new_event_then_fail))
    work.run(claimed(), session_scope)
    assert jobs_of(person, "status, attempt") == [("dead", 5), ("queued", 0)]

    answer_with(JobTitleExtractor())
    work.run(claimed(), session_scope)
    assert jobs_of(person) == [("done",)]


def test_a_job_waits_until_the_account_accepts_the_current_notice(answer_with, account, person):
    rows("UPDATE users SET privacy_notice_version = NULL WHERE id = :u", u=account)
    add_events(person, 5)
    assert claim() is None

    rows("UPDATE users SET privacy_notice_version = :v WHERE id = :u", v=PRIVACY_NOTICE_VERSION, u=account)
    assert claimed().person_id == person


def test_deleting_the_person_while_the_ai_answers_ends_quietly(account, person, answer_with, caplog):
    add_events(person, 5)
    answer_with(JobTitleExtractor(lambda: rows("DELETE FROM persons WHERE id = :p", p=person)))

    work.run(claimed(), session_scope)

    assert jobs_of(person) == job_title(person) == []
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_every_line_of_a_job_carries_its_number_and_no_user_text(account, person, answer_with, caplog):
    add_events(person, 5)
    answer_with(fail_with(KeyError(SECRET)))
    job = claimed()
    formatter = JsonFormatter()
    lines = []

    class Capture(logging.Handler):
        def emit(self, record):
            lines.append(json.loads(formatter.format(record)))

    logger = logging.getLogger("app")
    handler, level = Capture(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        work.run(job, session_scope)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)

    assert {line["request_id"] for line in lines} == {f"job-{job.id}.1"}
    assert {line["user_id"] for line in lines} == {account}
    assert [line["message"] for line in lines] == ["ai_call", "step_failed", "job_finished"]
    call, failed, finished = lines
    assert (call["error_type"], failed["step"], failed["error_type"]) == ("KeyError", "job_promote", "KeyError")
    assert failed["error"][0]["at"][-1].startswith("tests/test_jobs.py:")
    assert (finished["kind"], finished["attempt"], finished["outcome"]) == ("promote", 1, "queued")
    assert SECRET not in json.dumps(lines, ensure_ascii=False)
    assert jobs_of(person, "last_error") == [("KeyError",)]


def test_finished_jobs_are_removed_after_a_week_but_dead_ones_stay(account):
    old = "now() - interval '8 days'"
    recent = "now() - interval '6 days'"
    people = {name: create_person(account) for name in ("old done", "recent done", "old dead")}
    for name, status, finished in (
        ("old done", "done", old),
        ("recent done", "done", recent),
        ("old dead", "dead", old),
    ):
        rows(
            "INSERT INTO jobs (kind, person_id, status, attempt, finished_at, last_error)"
            f" VALUES ('promote', :p, '{status}', 1, {finished}, 'timeout')",
            p=people[name],
        )

    with session_scope() as session:
        store.delete_old_done(session)

    left = {person_id for (person_id,) in rows("SELECT person_id FROM jobs")}
    assert left == {people["recent done"], people["old dead"]}
