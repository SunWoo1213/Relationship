from __future__ import annotations

import json
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import OperationalError

import app.worker as worker
from app import turns as turn_pool
from app.agent import FakeProposer
from app.chat import turns, work
from app.db.session import session_scope
from app.settings import LIMITS
from tests.chat_client import send
from tests.fake_openai_server import fake_openai_env
from tests.job_helpers import rows
from tests.live_server import serve
from tests.test_chat_turns import ATE, Pause, answer_to, events, fail_with, messages_of, status_url, turns_of
from tests.test_promotion_after_chat import meal, propose, wait_until
from tests.test_request_log import log_text as log_text
from tests.test_turn_retry import retry
from tests.test_turns import account_held_by_someone_else
from tests.test_turns import ai as ai
from tests.test_turns import app as app
from tests.test_turns import client as client
from tests.test_turns import people as people

pytestmark = pytest.mark.dbtest

LEASE_RAN_OUT = "UPDATE turns SET lease_until = now() - interval '1 second' WHERE user_id = :u AND status = 'running'"


@pytest.fixture(autouse=True)
def lunch(app):
    propose(app, {ATE: [meal("민수")], "안녕": []})


def accepted(client, utterance=ATE):
    key = uuid.uuid4()
    with session_scope() as session:
        turns.accept(session, client.user_id, key, utterance, datetime.now(timezone.utc))
    return key


def crashed(client, utterance=ATE, tries=1):
    key = accepted(client, utterance)
    with session_scope() as session:
        assert turns.claim(session, client.user_id)
    rows("UPDATE turns SET tries = :t WHERE request_key = :k", t=tries, k=key)
    rows(LEASE_RAN_OUT, u=client.user_id)
    return key


def attempts(client):
    return [(status, attempt) for status, _, attempt, _ in turns_of(client.user_id)]


@contextmanager
def running_worker(monkeypatch):
    monkeypatch.setattr(worker, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(worker, "UPKEEP_SECONDS", 0.05)
    stop = threading.Event()
    thread = threading.Thread(target=worker.loop, args=(stop,))
    with fake_openai_env(monkeypatch) as fake_openai:
        thread.start()
        try:
            yield fake_openai
        finally:
            stop.set()
            thread.join(timeout=10)


@pytest.mark.parametrize("left_behind", [accepted, crashed])
def test_sending_the_same_key_again_finishes_a_message_a_dead_server_left_behind(client, ai, people, left_behind):
    key = left_behind(client)
    pause = Pause(ai)

    resp = send(client, ATE, key)
    pause.release.set()

    assert (resp.status_code, resp.headers["Retry-After"], resp.json()["reply"]) == (202, "1", None)
    assert answer_to(client, key)["turn"]["status"] == "done"
    assert events(people) == 1
    assert [role for role, _ in messages_of(client.user_id)] == ["user", "assistant"]


def test_a_new_message_is_not_stuck_behind_one_a_dead_server_left_behind(client, people):
    crashed(client)
    key = uuid.uuid4()

    resp = send(client, "안녕", key)

    assert resp.status_code == 202
    assert answer_to(client, key)["turn"]["status"] == "done"
    assert attempts(client) == [("done", 2), ("done", 1)]
    assert events(people) == 1


@pytest.mark.parametrize("left_behind", [accepted, crashed])
def test_the_worker_finishes_a_message_nobody_else_will(client, monkeypatch, left_behind):
    key = left_behind(client, "안녕")
    rows("UPDATE turns SET queued_at = now() - interval '6 seconds' WHERE user_id = :u", u=client.user_id)

    with running_worker(monkeypatch):
        wait_until(lambda: attempts(client)[0][0] == "done")

    assert client.get(status_url(key)).json()["reply"]


def test_the_worker_leaves_a_message_alone_while_its_server_may_still_take_it(client, monkeypatch):
    accepted(client, "안녕")

    with running_worker(monkeypatch):
        time.sleep(0.5)

    assert attempts(client) == [("queued", 0)]


def test_the_worker_does_not_touch_messages_of_an_account_that_has_not_agreed(client, monkeypatch):
    accepted(client, "안녕")
    rows("UPDATE turns SET queued_at = now() - interval '6 seconds' WHERE user_id = :u", u=client.user_id)
    rows("UPDATE users SET privacy_notice_version = NULL WHERE id = :u", u=client.user_id)

    with running_worker(monkeypatch):
        time.sleep(0.5)

    assert attempts(client) == [("queued", 0)]


def test_a_message_that_kills_its_server_every_time_is_given_up_and_can_be_retried(client, people, log_text):
    key = crashed(client, tries=LIMITS.turn_max_tries)

    send(client, ATE, key)
    given_up = answer_to(client, key)
    retried = retry(client, key).json()

    (turn_id,) = rows("SELECT id FROM turns WHERE user_id = :u", u=client.user_id)[0]
    lines = [json.loads(line) for line in log_text().splitlines()]
    assert [
        (line["turn_id"], line["attempt"], line["status"]) for line in lines if line["message"] == "turn_lease_expired"
    ] == [(turn_id, 1, "failed")]
    assert (given_up["turn"]["status"], given_up["turn"]["error"]) == ("failed", "gave_up")
    assert retried["turn"]["status"] == "done"
    assert events(people) == 1


def test_a_message_waiting_when_the_server_stops_is_left_for_the_next_server(app, client, ai, people):
    key, waiting = accepted(client), accepted(client, "안녕")
    pause = Pause(ai)

    with serve(app, client.cookies) as http:
        send(http, ATE, key)
        assert pause.reached.wait(10)
        threading.Timer(0.5, pause.release.set).start()
    when_stopped = attempts(client)
    turn_pool.add_turns(app)

    send(client, "안녕", waiting)

    assert when_stopped == [("done", 1), ("queued", 0)]
    assert answer_to(client, waiting)["turn"]["status"] == "done"


def test_a_run_that_cannot_even_record_its_failure_is_logged(app, client, monkeypatch, log_text):
    def lose_the_database(*args):
        raise OperationalError("", {}, Exception())

    monkeypatch.setattr(turns, "fail", lose_the_database)
    fail_with(app, KeyError())

    resp = send(client, ATE, accepted(client))

    def crashes():
        lines = [json.loads(line) for line in log_text().splitlines()]
        return [line for line in lines if line["message"] == "turn_crashed"]

    wait_until(crashes)
    assert resp.status_code == 202
    assert [(line["user_id"], line["request_id"]) for line in crashes()] == [
        (client.user_id, resp.headers["X-Request-ID"])
    ]


def test_a_run_that_was_too_slow_writes_nothing_after_another_run_finished(client, ai, people, log_text):
    def someone_else_finishes_it(step):
        if ai.steps == ["embed", "judge"]:
            rows(LEASE_RAN_OUT, u=client.user_id)
            assert work.run_next(client.user_id, session_scope, providers)

    providers = work.Providers(FakeProposer(table={ATE: [meal("민수")]}), ai, ai.embed)
    ai.during = someone_else_finishes_it

    resp = send(client, ATE)

    assert (resp.status_code, resp.json()["turn"]["status"]) == (200, "done")
    assert attempts(client) == [("done", 2)]
    assert events(people) == 1
    assert [role for role, _ in messages_of(client.user_id)] == ["user", "assistant"]
    messages = [json.loads(line)["message"] for line in log_text().splitlines()]
    assert [m for m in messages if m in ("turn_lost", "step_failed")] == ["turn_lost"]


def test_a_message_kept_out_by_a_lock_runs_again_by_itself(client, people, monkeypatch):
    monkeypatch.setattr(turn_pool, "LIMITS", LIMITS._replace(db_lock_timeout_ms=300))
    held = threading.Event()

    def hold():
        with account_held_by_someone_else(client.user_id):
            held.set()
            wait_until(lambda: attempts(client) and attempts(client)[0][1] == 2)

    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(5)
    resp = send(client, ATE)
    holder.join(10)

    assert (resp.status_code, resp.json()["turn"]["status"]) == (200, "done")
    assert attempts(client)[0][1] >= 2
    assert events(people) == 1
