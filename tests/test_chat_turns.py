from __future__ import annotations

import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.agent import FakeProposer, LoopError
from app.api.deps import get_proposer
from app.db.session import SessionLocal
from app.er.types import JudgeUnavailable
from app.tools.types import InvalidValue
from tests.auth_helpers import committed_login
from tests.chat_client import press, send
from tests.job_helpers import rows
from tests.live_server import cookie_header, serve
from tests.test_promotion_after_chat import meal, propose, wait_until
from tests.test_request_log import log_text as log_text
from tests.test_turns import ai as ai
from tests.test_turns import app as app
from tests.test_turns import client as client
from tests.test_turns import people as people

pytestmark = pytest.mark.dbtest

ATE = "점심 먹었어"


@pytest.fixture(autouse=True)
def lunch(app):
    propose(app, {ATE: [meal("민수")], "안녕": []})


def events(people):
    return rows("SELECT count(*) FROM events WHERE person_id = ANY(:p)", p=list(people.values()))[0][0]


def turns_of(user_id):
    return rows("SELECT status, error_code, attempt, ai_calls FROM turns WHERE user_id = :u ORDER BY id", u=user_id)


def messages_of(user_id):
    return rows("SELECT role, content FROM chat_messages WHERE user_id = :u ORDER BY id", u=user_id)


def status_url(key):
    return f"/chat/turns/{key}"


def answer_to(client, key):
    def asked():
        answers.append(client.get(status_url(key)).json())
        return answers[-1]["turn"]["status"] in ("done", "failed")

    answers = []
    wait_until(asked)
    return answers[-1]


class Pause:
    def __init__(self, ai, step="embed"):
        self.reached, self.release = threading.Event(), threading.Event()
        ai.during = self._hold
        self._step = step

    def _hold(self, step):
        if step == self._step:
            self.reached.set()
            assert self.release.wait(20)


def test_a_chat_without_a_key_is_refused_before_anything_is_saved(client, ai):
    resp = client.post("/chat", json={"utterance": ATE})

    assert (resp.status_code, resp.json()) == (400, {"detail": {"code": "idempotency_key_missing"}})
    assert (messages_of(client.user_id), ai.steps) == ([], [])


@pytest.mark.parametrize(
    "key",
    [
        "",
        "abc",
        '"6f1f3c1e-9a52-4f5e-8f0b-0d8c7b5f2a10"',
        "6f1f3c1e9a524f5e8f0b0d8c7b5f2a10",
        "{6f1f3c1e-9a52-4f5e-8f0b-0d8c7b5f2a10}",
        "urn:uuid:6f1f3c1e-9a52-4f5e-8f0b-0d8c7b5f2a10",
    ],
)
def test_a_chat_with_a_malformed_key_is_refused(client, key):
    resp = client.post("/chat", json={"utterance": ATE}, headers={"Idempotency-Key": key})

    assert (resp.status_code, resp.json()) == (400, {"detail": {"code": "idempotency_key_invalid"}})
    assert messages_of(client.user_id) == []


def test_login_and_consent_are_checked_before_the_key(app, client):
    anonymous = TestClient(app, base_url="https://testserver")
    assert anonymous.post("/chat", json={"utterance": ATE}).status_code == 401

    rows("UPDATE users SET privacy_notice_version = NULL WHERE id = :u", u=client.user_id)
    refused = client.post("/chat", json={"utterance": ATE})

    assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "notice_required")


def test_the_same_key_sent_after_the_answer_gets_the_same_answer_and_runs_nothing(client, ai, people):
    key = uuid.uuid4()

    first = send(client, ATE, key)
    asked = list(ai.steps)
    again = send(client, ATE, str(key).upper())
    looked_up = client.get(status_url(str(key).upper()))

    assert first.status_code == 200
    assert first.json()["turn"] == {"key": str(key), "status": "done", "error": None, "retry_until": None}
    assert first.json()["stored"]["events"] == 1
    assert (again.status_code, again.json()) == (200, first.json())
    assert (looked_up.status_code, looked_up.json()) == (200, first.json())
    assert (events(people), ai.steps) == (1, asked)
    assert [role for role, _ in messages_of(client.user_id)] == ["user", "assistant"]


def test_the_same_key_sent_while_the_turn_runs_is_told_to_wait(app, client, ai, people):
    key = uuid.uuid4()
    pause = Pause(ai)

    with serve(app, client.cookies) as http, ThreadPoolExecutor(1) as pool:
        first = pool.submit(send, http, ATE, key)
        assert pause.reached.wait(10)
        again = send(http, ATE, key)
        looked_up = http.get(status_url(key))
        pause.release.set()
        answered = first.result(20)

    running = {"key": str(key), "status": "running", "error": None, "retry_until": None}
    assert (again.status_code, again.headers["Retry-After"]) == (202, "1")
    assert (looked_up.status_code, looked_up.headers["Retry-After"]) == (200, "1")
    assert again.json() == looked_up.json()
    assert (again.json()["turn"], again.json()["reply"], again.json()["stored"]) == (running, None, None)
    assert (answered.status_code, answered.json()["turn"]["status"]) == (200, "done")
    assert (events(people), ai.steps) == (1, ["embed", "judge"])


def test_the_same_key_sent_many_times_at_once_is_answered_once_and_saves_one_event(app, client, ai, people):
    key = uuid.uuid4()
    pause = Pause(ai)

    with serve(app, client.cookies) as http, ThreadPoolExecutor(8) as pool:
        sent = [pool.submit(send, http, ATE, key) for _ in range(8)]
        assert pause.reached.wait(10)
        wait_until(lambda: sum(resp.done() for resp in sent) == 7)
        pause.release.set()
        codes = sorted(resp.result(20).status_code for resp in sent)
        final = http.get(status_url(key)).json()

    assert codes == [200] + [202] * 7
    assert final["turn"]["status"] == "done"
    assert (events(people), ai.steps) == (1, ["embed", "judge"])


def test_a_key_used_for_other_words_is_refused(client, people):
    key = uuid.uuid4()
    send(client, ATE, key)

    resp = send(client, "안녕", key)

    assert (resp.status_code, resp.json()) == (422, {"detail": {"code": "idempotency_key_reused"}})
    assert len(messages_of(client.user_id)) == 2


def test_one_accounts_key_says_nothing_about_another_account(app, client, people):
    key = uuid.uuid4()
    send(client, "안녕", key)

    with committed_login(app, SessionLocal) as stranger:
        not_mine = [stranger.get(status_url(k)) for k in (key, uuid.uuid4(), "not-a-key")]
        their_own = send(stranger, "다른 말이야", key)

    assert [(resp.status_code, resp.json()) for resp in not_mine] == [(404, {"detail": {"code": "not_found"}})] * 3
    assert (their_own.status_code, their_own.json()["turn"]["status"]) == (200, "done")
    assert messages_of(client.user_id)[0] == ("user", "안녕")


def test_looking_up_a_turn_needs_login_but_not_consent(app, client, people):
    key = uuid.uuid4()
    send(client, "안녕", key)
    rows("UPDATE users SET privacy_notice_version = NULL WHERE id = :u", u=client.user_id)

    assert client.get(status_url(key)).status_code == 200
    assert TestClient(app, base_url="https://testserver").get(status_url(key)).status_code == 401


class Failing:
    def __init__(self, error):
        self.error = error
        self.asked = []

    def propose(self, utterance, now):
        self.asked.append(utterance)
        raise self.error


def fail_with(app, error):
    failing = Failing(error)
    app.dependency_overrides[get_proposer] = lambda: failing
    return failing


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (JudgeUnavailable("timeout"), "ai_unavailable"),
        (LoopError("비밀"), "turn_failed"),
        (InvalidValue("비밀"), "turn_failed"),
        (KeyError("비밀"), "internal_error"),
    ],
)
def test_a_failed_turn_keeps_the_words_and_is_not_run_again_by_sending_it_again(app, client, people, error, code):
    failing = fail_with(app, error)
    key = uuid.uuid4()

    first = send(client, ATE, key)
    again = send(client, ATE, key)
    looked_up = client.get(status_url(key))

    turn = first.json()["turn"]
    assert (first.status_code, turn["status"], turn["error"]) == (200, "failed", code)
    assert (first.json()["reply"], first.json()["stored"], first.json()["pending_question"]) == (None, None, None)
    assert first.json() == again.json() == looked_up.json()
    assert failing.asked == [ATE]
    assert messages_of(client.user_id) == [("user", ATE)]
    assert turns_of(client.user_id) == [("failed", code, 1, 1)]


def test_messages_sent_while_one_runs_are_told_to_wait_and_run_one_after_the_other(app, client, ai, people):
    later = {uuid.uuid4(): "안녕", uuid.uuid4(): ATE}
    pause = Pause(ai)

    with serve(app, client.cookies) as http, ThreadPoolExecutor(1) as pool:
        first = pool.submit(send, http, ATE)
        assert pause.reached.wait(10)
        told = [send(http, words, key) for key, words in later.items()]
        waiting = [status for status, *_ in turns_of(client.user_id)]
        pause.release.set()
        answers = [first.result(20).json(), *(answer_to(http, key) for key in later)]
        history = http.get("/chat/history").json()

    assert [(resp.status_code, resp.headers["Retry-After"]) for resp in told] == [(202, "1")] * 2
    assert [resp.json()["turn"]["status"] for resp in told] == ["queued", "queued"]
    assert waiting == ["running", "queued", "queued"]
    assert [answer["turn"]["status"] for answer in answers] == ["done"] * 3
    assert [item["content"] for item in history if item["role"] == "user"] == [ATE, "안녕", ATE]
    assert [item["content"] for item in history if item["role"] != "user"] == [answer["reply"] for answer in answers]
    assert rows("SELECT bool_and(t.finished_at <= n.finished_at) FROM turns t JOIN turns n ON n.id > t.id"
                " WHERE t.user_id = :u AND n.user_id = :u", u=client.user_id) == [(True,)]
    assert ai.steps == ["embed", "judge"] * 2


def test_a_message_that_waited_its_turn_is_logged_apart_from_the_request_before_it(
    app, client, ai, people, log_text
):
    key = uuid.uuid4()
    pause = Pause(ai)

    with serve(app, client.cookies) as http, ThreadPoolExecutor(1) as pool:
        first = pool.submit(send, http, ATE)
        assert pause.reached.wait(10)
        send(http, ATE, key)
        pause.release.set()
        answer_to(http, key)
        request_id = first.result(20).headers["X-Request-ID"]

    lines = [json.loads(line) for line in log_text().splitlines()]
    calls = [line for line in lines if line["message"] == "ai_call"]
    assert [line["step"] for line in calls] == ["propose", "embed", "judge"] * 2
    assert {line["user_id"] for line in calls} == {client.user_id}
    assert {line["request_id"] for line in calls[:3]} == {request_id}
    assert len({line["request_id"] for line in calls[3:]} - {request_id}) == 1


def test_other_accounts_do_not_wait_for_a_running_turn(app, client, ai, people):
    pause = Pause(ai)

    with (
        committed_login(app, SessionLocal) as stranger,
        serve(app, client.cookies) as http,
        ThreadPoolExecutor(1) as pool,
    ):
        first = pool.submit(send, http, ATE)
        assert pause.reached.wait(10)
        answered = send(http, "안녕", headers=cookie_header(stranger.cookies)).json()["turn"]["status"]
        pause.release.set()
        first.result(20)

    assert answered == "done"


def test_history_shows_the_turn_of_each_message_i_sent(app, client, people):
    rows("INSERT INTO chat_messages (user_id, role, content) VALUES (:u, 'user', '옛말')", u=client.user_id)
    done, failed = uuid.uuid4(), uuid.uuid4()
    send(client, "안녕", done)
    fail_with(app, KeyError())
    send(client, ATE, failed)

    old, mine, answer, unanswered = client.get("/chat/history").json()

    assert (old["content"], old["turn"]) == ("옛말", None)
    assert mine["turn"] == {"key": str(done), "status": "done", "error": None, "retry_until": None}
    assert (answer["role"], answer["turn"]) == ("assistant", None)
    assert (unanswered["content"], unanswered["turn"]["key"]) == (ATE, str(failed))
    assert (unanswered["turn"]["status"], unanswered["turn"]["error"]) == ("failed", "internal_error")


def test_the_question_of_a_finished_turn_shows_whether_it_is_still_open(app, client, ai, people):
    propose(app, {"하준이랑 먹었어": [meal("하준")]})
    key = uuid.uuid4()
    asked = send(client, "하준이랑 먹었어", key).json()["pending_question"]

    press(client, asked["question_id"], "민수")
    again = send(client, "하준이랑 먹었어", key).json()["pending_question"]

    assert asked["status"] == "pending"
    assert again == {**asked, "status": "answered"}


def test_a_run_that_lost_its_turn_writes_nothing(client, ai, people):
    def someone_takes_the_turn_away_once(step):
        if ai.steps == ["embed", "judge"]:
            rows("UPDATE turns SET status = 'queued', lease_until = NULL WHERE user_id = :u", u=client.user_id)

    ai.during = someone_takes_the_turn_away_once

    resp = send(client, ATE)

    assert (resp.status_code, resp.json()["turn"]["status"]) == (200, "done")
    assert turns_of(client.user_id) == [("done", None, 2, 6)]
    assert events(people) == 1
    assert [role for role, _ in messages_of(client.user_id)] == ["user", "assistant"]


def test_a_failure_is_logged_with_the_turn_and_the_place_but_not_the_words(app, client, people, log_text):
    fail_with(app, KeyError("비밀"))

    resp = send(client, ATE)

    (turn_id,) = rows("SELECT id FROM turns WHERE user_id = :u", u=client.user_id)[0]
    lines = [json.loads(line) for line in log_text().splitlines()]
    (failure,) = [line for line in lines if line["message"] == "step_failed"]
    assert (failure["step"], failure["turn_id"], failure["attempt"]) == ("turn", turn_id, 1)
    assert (failure["user_id"], failure["request_id"]) == (client.user_id, resp.headers["X-Request-ID"])
    assert failure["error"][0]["type"] == "builtins.KeyError"
    assert "비밀" not in log_text() and ATE not in log_text()


def test_the_ai_reads_dates_as_of_the_moment_the_message_was_received(app, client, people):
    seen = []

    class Clock(FakeProposer):
        def propose(self, utterance, now):
            seen.append(now)
            return super().propose(utterance, now)

    app.dependency_overrides[get_proposer] = lambda: Clock()

    send(client, "안녕")

    assert rows("SELECT received_at FROM turns WHERE user_id = :u", u=client.user_id) == [(seen[0],)]
