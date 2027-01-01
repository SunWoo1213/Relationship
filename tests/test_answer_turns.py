from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.agent import FakeProposer
from app.api.deps import get_proposer
from app.db.session import SessionLocal
from tests.auth_helpers import committed_login
from tests.chat_client import press, send
from tests.job_helpers import rows
from tests.live_server import serve
from tests.test_chat_turns import Pause, answer_to, events, messages_of, status_url, turns_of
from tests.test_promotion_after_chat import meal, wait_until
from tests.test_turn_recovery import LEASE_RAN_OUT, running_worker
from tests.test_turn_retry import retry
from tests.test_turns import ai as ai
from tests.test_turns import app as app
from tests.test_turns import client as client
from tests.test_turns import people as people

pytestmark = pytest.mark.dbtest

WITH_HAJUN = "하준이랑 지훈이랑 먹었어"
ONE_PRESS = ["embed", "embed", "judge"]
REUSED = (422, {"detail": {"code": "idempotency_key_reused"}})


@pytest.fixture
def heard(app):
    words = []

    class Listening(FakeProposer):
        def propose(self, utterance, now):
            words.append(utterance)
            return super().propose(utterance, now)

    table = {WITH_HAJUN: [meal("하준"), meal("지훈")], "안녕": []}
    app.dependency_overrides[get_proposer] = lambda: Listening(table=table)
    return words


@pytest.fixture
def asked(client, ai, people, heard):
    question = send(client, WITH_HAJUN).json()["pending_question"]
    assert (question["kind"], "민수" in question["options"]) == ("identity", True)
    ai.steps.clear()
    heard.clear()
    return question


def left_behind(client, question, answer):
    key = uuid.uuid4()
    question_id = question["question_id"]
    rows("UPDATE pending_questions SET answer = :a, answered_at = now() WHERE id = :q", a=answer, q=question_id)
    rows(
        "WITH turn AS (INSERT INTO turns (user_id, request_key, kind, question_id, received_at, queued_at)"
        " VALUES (:u, :k, 'answer', :q, now(), now() - interval '6 seconds') RETURNING id)"
        " INSERT INTO chat_messages (user_id, role, content, question_id, turn_id)"
        " SELECT :u, 'user', :a, :q, id FROM turn",
        u=client.user_id,
        k=key,
        q=question_id,
        a=answer,
    )
    return key


def answers_of(client):
    return rows(
        "SELECT t.status, t.error_code, t.attempt, p.answer FROM pending_questions p"
        " LEFT JOIN turns t ON t.question_id = p.id WHERE p.user_id = :u ORDER BY p.id",
        u=client.user_id,
    )


NOT_ANSWERED = [(None, None, None, None)]


def test_a_chip_answer_waiting_in_line_continues_the_question_it_answers(client, ai, people, heard, asked):
    key, later = left_behind(client, asked, "민수"), uuid.uuid4()

    send(client, "안녕", later)
    answer_to(client, later)

    answered = client.get(status_url(key)).json()
    assert (answered["turn"]["status"], answered["stored"]["events"]) == ("done", 2)
    assert (events(people), heard, ai.steps) == (2, ["안녕"], ONE_PRESS)
    history = [item["content"] for item in client.get("/chat/history").json()]
    assert history[2:5] == ["민수", answered["reply"], "안녕"]


def test_the_worker_continues_a_chip_answer_without_asking_the_ai_to_read_it(client, asked, monkeypatch):
    key = left_behind(client, asked, asked["options"][-1])

    with running_worker(monkeypatch) as fake_openai:
        wait_until(lambda: turns_of(client.user_id)[-1][0] == "done")

    answered = client.get(status_url(key)).json()
    assert answered["pending_question"]["kind"] == "new_person"
    assert fake_openai.requests == []


def test_a_failed_chip_answer_can_be_retried_after_its_question_went_stale(client, ai, people, asked):
    def no_embedding(step):
        raise RuntimeError("embedding down")

    key, later = left_behind(client, asked, "민수"), uuid.uuid4()
    ai.during = no_embedding
    send(client, "안녕", later)
    answer_to(client, later)
    failed = client.get(status_url(key)).json()["turn"]
    ai.during = lambda step: None
    rows("UPDATE pending_questions SET created_at = now() - interval '30 hours' WHERE user_id = :u", u=client.user_id)

    retried = [retry(client, key), retry(client, key)]

    assert (failed["status"], failed["error"]) == ("failed", "internal_error")
    assert [(resp.status_code, resp.json()["turn"]["status"]) for resp in retried] == [(200, "done")] * 2
    assert events(people) == 2


def test_a_chip_answer_needs_a_key(client, asked):
    url = f"/answers/{asked['question_id']}"

    missing = client.post(url, json={"answer": "민수"})
    malformed = client.post(url, json={"answer": "민수"}, headers={"Idempotency-Key": "abc"})

    assert (missing.status_code, missing.json()) == (400, {"detail": {"code": "idempotency_key_missing"}})
    assert (malformed.status_code, malformed.json()) == (400, {"detail": {"code": "idempotency_key_invalid"}})
    assert (answers_of(client), len(messages_of(client.user_id))) == (NOT_ANSWERED, 2)


def test_the_same_chip_answer_sent_again_gets_the_same_answer_and_runs_nothing(client, ai, people, heard, asked):
    key = uuid.uuid4()

    first = press(client, asked["question_id"], "민수", key)
    steps = list(ai.steps)
    again = press(client, asked["question_id"], "민수", str(key).upper())
    looked_up = client.get(status_url(key))

    assert first.status_code == 200
    assert first.json()["turn"] == {"key": str(key), "status": "done", "error": None, "retry_until": None}
    assert (first.json()["stored"]["events"], first.json()["pending_question"]) == (2, None)
    assert (again.text, looked_up.text) == (first.text, first.text)
    assert (events(people), heard, steps, ai.steps) == (2, [], ONE_PRESS, ONE_PRESS)
    *_, mine, reply = client.get("/chat/history").json()
    assert (mine["content"], mine["question_id"], mine["turn"]) == ("민수", asked["question_id"], first.json()["turn"])
    assert (reply["role"], reply["content"]) == ("assistant", first.json()["reply"])
    assert len(messages_of(client.user_id)) == 4


def test_the_same_chip_answer_sent_many_times_at_once_is_saved_once(app, client, ai, people, asked):
    key = uuid.uuid4()

    with serve(app, client.cookies) as http, ThreadPoolExecutor(8) as pool:
        sent = list(pool.map(lambda _: press(http, asked["question_id"], "민수", key), range(8)))

    assert {resp.status_code for resp in sent} <= {200, 202}
    assert client.get(status_url(key)).json()["turn"]["status"] == "done"
    assert (events(people), ai.steps) == (2, ONE_PRESS)
    assert answers_of(client) == [("done", None, 1, "민수")]
    assert len(messages_of(client.user_id)) == 4


def test_two_devices_picking_different_chips_ask_the_ai_only_for_the_first(app, client, ai, people, asked):
    picks = asked["options"][:2] * 3

    with serve(app, client.cookies) as http, ThreadPoolExecutor(len(picks)) as pool:
        sent = list(pool.map(lambda pick: press(http, asked["question_id"], pick), picks))

    refused = [resp.json()["detail"]["code"] for resp in sent if resp.status_code == 409]
    assert sorted(resp.status_code for resp in sent) == [200] + [409] * 5
    assert refused == ["already_answered"] * 5
    assert ai.steps == ONE_PRESS
    assert [(status, attempt) for status, _, attempt, _ in answers_of(client)] == [("done", 1)]


def test_a_key_belongs_to_one_answer_to_one_question(client, asked):
    of_a_message, of_a_chip = uuid.uuid4(), uuid.uuid4()
    send(client, "안녕", of_a_message)
    other = send(client, WITH_HAJUN).json()["pending_question"]
    press(client, asked["question_id"], "민수", of_a_chip)
    saved = (answers_of(client), messages_of(client.user_id))

    refused = [
        press(client, other["question_id"], "민수", of_a_message),
        press(client, asked["question_id"], asked["options"][-1], of_a_chip),
        press(client, other["question_id"], "민수", of_a_chip),
        send(client, "민수", of_a_chip),
    ]

    assert [(resp.status_code, resp.json()) for resp in refused] == [REUSED] * 4
    assert (answers_of(client), messages_of(client.user_id)) == saved


def test_an_answer_that_cannot_be_taken_leaves_the_question_open_and_the_key_unused(app, client, ai, people, asked):
    question_id, key = asked["question_id"], uuid.uuid4()
    set_age = "UPDATE pending_questions SET created_at = now() - :ago * interval '1 second' WHERE id = :q"
    set_notice = "UPDATE users SET privacy_notice_version = :v WHERE id = :u"

    refused = [press(client, question_id, "아무거나", key), press(client, 999_999_999, "민수", key)]
    with committed_login(app, SessionLocal) as stranger:
        refused.append(press(stranger, question_id, "민수", key))
    rows(set_age, ago=24 * 3600 + 1, q=question_id)
    refused.append(press(client, question_id, "민수", key))
    rows(set_age, ago=0, q=question_id)
    (agreed,) = rows("SELECT privacy_notice_version FROM users WHERE id = :u", u=client.user_id)[0]
    rows(set_notice, v=None, u=client.user_id)
    refused.append(press(client, question_id, "민수", key))
    rows(set_notice, v=agreed, u=client.user_id)

    assert [(resp.status_code, resp.json()["detail"]["code"]) for resp in refused] == [
        (422, "invalid_value"),
        (404, "not_found"),
        (404, "not_found"),
        (409, "expired"),
        (403, "notice_required"),
    ]
    assert (answers_of(client), len(messages_of(client.user_id)), ai.steps) == (NOT_ANSWERED, 2, [])
    assert press(client, question_id, "민수", key).json()["turn"]["status"] == "done"


def test_a_chip_answer_the_ai_failed_on_stays_answered_and_can_be_retried(client, ai, people, asked):
    def no_embedding(step):
        raise RuntimeError("embedding down")

    key = uuid.uuid4()
    ai.during = no_embedding
    failed = press(client, asked["question_id"], "민수", key)
    again = press(client, asked["question_id"], "민수", key)
    with_a_new_key = press(client, asked["question_id"], "민수")
    asked_of_ai = list(ai.steps)
    ai.during = lambda step: None
    retried = retry(client, key)

    turn = failed.json()["turn"]
    assert (failed.status_code, turn["status"], turn["error"]) == (200, "failed", "internal_error")
    assert (failed.json()["reply"], failed.json()["stored"]) == (None, None)
    assert again.json() == failed.json()
    assert (with_a_new_key.status_code, with_a_new_key.json()["detail"]["code"]) == (409, "already_answered")
    assert asked_of_ai == ["embed"]
    assert (retried.json()["turn"]["status"], events(people)) == ("done", 2)


def test_sending_a_chip_answer_again_finishes_what_a_dead_server_left_behind(client, people, asked):
    key = left_behind(client, asked, "민수")
    rows(
        "UPDATE turns SET status = 'running', attempt = 1, tries = 1, lease_until = now() WHERE request_key = :k",
        k=key,
    )
    rows(LEASE_RAN_OUT, u=client.user_id)

    resp = press(client, asked["question_id"], "민수", key)

    assert resp.status_code == 202
    assert answer_to(client, key)["turn"]["status"] == "done"
    assert answers_of(client) == [("done", None, 2, "민수")]
    assert events(people) == 2


def test_a_chip_pressed_while_a_message_runs_is_told_to_wait_and_takes_its_turn_after_it(
    app, client, ai, people, asked
):
    key = uuid.uuid4()
    pause = Pause(ai)
    app.dependency_overrides[get_proposer] = lambda: FakeProposer(table={"먹었어": [meal("지훈")]})

    with serve(app, client.cookies) as http, ThreadPoolExecutor(1) as pool:
        message = pool.submit(send, http, "먹었어")
        assert pause.reached.wait(10)
        chip = press(http, asked["question_id"], "민수", key)
        meanwhile = [status for status, *_ in turns_of(client.user_id)][1:]
        pause.release.set()
        finished = [message.result(20).json(), answer_to(http, key)]

    assert (chip.status_code, chip.headers["Retry-After"]) == (202, "1")
    assert meanwhile == ["running", "queued"]
    assert [answer["turn"]["status"] for answer in finished] == ["done", "done"]
    assert events(people) == 3
