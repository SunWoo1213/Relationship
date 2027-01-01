from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.agent import FakeProposer
from app.api.deps import get_proposer
from app.chat import turns, work
from app.db.session import SessionLocal, session_scope
from app.er.judge import FakeJudge
from app.er.types import JudgeUnavailable
from app.settings import LIMITS
from tests.auth_helpers import committed_login
from tests.chat_client import send
from tests.job_helpers import rows
from tests.live_server import serve
from tests.test_chat_turns import ATE, Pause, answer_to, events, fail_with, messages_of, status_url, turns_of
from tests.test_promotion_after_chat import meal, propose, wait_until
from tests.test_turns import ai as ai
from tests.test_turns import app as app
from tests.test_turns import client as client
from tests.test_turns import people as people

pytestmark = pytest.mark.dbtest

NOT_FOUND = (404, {"detail": {"code": "not_found"}})


def retry(client, key):
    return client.post(f"{status_url(key)}/retry")


@pytest.fixture
def failed(app, client, people):
    key = uuid.uuid4()
    fail_with(app, JudgeUnavailable("timeout"))
    assert send(client, ATE, key).json()["turn"]["status"] == "failed"
    propose(app, {ATE: [meal("민수")], "안녕": []})
    return key


def received(client, ago):
    rows("UPDATE turns SET received_at = now() - :ago WHERE user_id = :u", ago=ago, u=client.user_id)


def test_a_failed_message_can_be_retried_and_is_saved_once(client, people, failed):
    resp = retry(client, failed)
    again = [send(client, ATE, failed), retry(client, failed), client.get(status_url(failed))]

    assert (resp.status_code, resp.json()["turn"]["status"]) == (200, "done")
    assert resp.json()["stored"]["events"] == 1
    assert [(r.status_code, r.json()) for r in again] == [(200, resp.json())] * 3
    assert events(people) == 1
    assert messages_of(client.user_id) == [("user", ATE), ("assistant", resp.json()["reply"])]
    assert [(status, attempt) for status, _, attempt, _ in turns_of(client.user_id)] == [("done", 2)]


def test_a_failed_message_says_until_when_it_can_be_retried(client, failed):
    send(client, "안녕")
    (received_at,) = rows("SELECT received_at FROM turns WHERE request_key = :k", k=failed)[0]
    until = received_at + timedelta(hours=LIMITS.turn_retry_window_hours)

    shown = client.get(status_url(failed)).json()["turn"]
    in_history = [item["turn"] for item in client.get("/chat/history").json() if item["role"] == "user"]

    assert datetime.fromisoformat(shown["retry_until"]) == until
    assert in_history[0] == shown
    assert (in_history[1]["status"], in_history[1]["retry_until"]) == ("done", None)


def test_many_retries_at_once_run_the_message_once(app, client, ai, people, failed):
    ai.steps.clear()
    pause = Pause(ai)

    with serve(app, client.cookies) as http, ThreadPoolExecutor(6) as pool:
        sent = [pool.submit(retry, http, failed) for _ in range(6)]
        assert pause.reached.wait(10)
        wait_until(lambda: sum(r.done() for r in sent) == 5)
        meanwhile = [r.result() for r in sent if r.done()]
        pause.release.set()
        codes = sorted(r.result(20).status_code for r in sent)

    assert {(r.status_code, r.headers["Retry-After"]) for r in meanwhile} == {(202, "1")}
    assert {r.json()["turn"]["status"] for r in meanwhile} <= {"queued", "running"}
    assert codes == [200] + [202] * 5
    assert (events(people), ai.steps) == (1, ["embed", "judge"])


def test_a_retry_while_another_message_runs_is_told_to_wait_and_runs_next(app, client, ai, people, failed):
    pause = Pause(ai)

    with serve(app, client.cookies) as http, ThreadPoolExecutor(1) as pool:
        running = pool.submit(send, http, ATE)
        assert pause.reached.wait(10)
        told = retry(http, failed)
        pause.release.set()
        answered = answer_to(http, failed)
        running.result(20)

    assert (told.status_code, told.headers["Retry-After"], told.json()["turn"]["status"]) == (202, "1", "queued")
    assert (answered["turn"]["status"], answered["stored"]["events"]) == ("done", 1)


def test_a_message_that_failed_more_than_a_day_ago_is_not_run_again(client, people, failed):
    received(client, timedelta(hours=LIMITS.turn_retry_window_hours, minutes=1))

    resp = retry(client, failed)

    assert (resp.status_code, resp.json()) == (409, {"detail": {"code": "retry_expired"}})
    assert turns_of(client.user_id) == [("failed", "ai_unavailable", 1, 1)]
    assert client.get("/chat/history").json()[0]["content"] == ATE


def test_a_message_retried_a_day_later_still_means_the_day_it_was_received(app, client, failed):
    seen = []

    class Clock(FakeProposer):
        def propose(self, utterance, now):
            seen.append(now)
            return super().propose(utterance, now)

    received(client, timedelta(hours=LIMITS.turn_retry_window_hours - 1))
    app.dependency_overrides[get_proposer] = lambda: Clock()

    assert retry(client, failed).status_code == 200

    assert rows("SELECT received_at FROM turns WHERE user_id = :u", u=client.user_id) == [(seen[0],)]


def test_only_the_owner_who_agreed_to_the_notice_can_retry(app, client, failed):
    with committed_login(app, SessionLocal) as stranger:
        refused = [retry(stranger, failed), retry(client, uuid.uuid4()), retry(client, "not-a-key")]
    rows("UPDATE users SET privacy_notice_version = NULL WHERE id = :u", u=client.user_id)
    not_agreed = retry(client, failed)

    assert [(r.status_code, r.json()) for r in refused] == [NOT_FOUND] * 3
    assert (not_agreed.status_code, not_agreed.json()["detail"]["code"]) == (403, "notice_required")
    assert retry(TestClient(app, base_url="https://testserver"), failed).status_code == 401
    assert turns_of(client.user_id)[0][0] == "failed"


def test_running_a_week_old_message_again_keeps_what_has_become_a_habit_since(client, people, fake_embedder):
    now = datetime.now(timezone.utc)
    received_at = now - timedelta(days=7)
    for day in (1, 2, 3, 4):
        rows(
            "INSERT INTO events (person_id, type, content, raw_utterance, occurred_at)"
            " VALUES (:p, 'meal', '밥', '밥', :t)",
            p=people["민수"],
            t=now - timedelta(days=day),
        )
    lunch = meal("민수")
    lunch["args"]["occurred_at"] = received_at.isoformat()
    with session_scope() as session:
        turns.accept(session, client.user_id, uuid.uuid4(), ATE, received_at)

    work.run_next(
        client.user_id,
        session_scope,
        work.Providers(FakeProposer(table={ATE: [lunch]}), FakeJudge(table={people["민수"]: 0.95}), fake_embedder),
    )

    assert turns_of(client.user_id)[0][0] == "done"
    ((habit,),) = rows("SELECT value FROM person_facts WHERE person_id = :p AND key = 'pattern:meal'", p=people["민수"])
    assert "5회" in habit
