from __future__ import annotations

import uuid

import pytest

from app.agent import FakeProposer
from app.api.deps import get_proposer
from tests.chat_client import send
from tests.job_helpers import rows
from tests.test_chat_turns import events, status_url, turns_of
from tests.test_promotion_after_chat import meal, wait_until
from tests.test_turn_recovery import running_worker
from tests.test_turn_retry import retry
from tests.test_turns import ai as ai
from tests.test_turns import app as app
from tests.test_turns import client as client
from tests.test_turns import people as people

pytestmark = pytest.mark.dbtest

WITH_HAJUN = "하준이랑 지훈이랑 먹었어"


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


def test_a_chip_answer_waiting_in_line_continues_the_question_it_answers(client, ai, people, heard, asked):
    key = left_behind(client, asked, "민수")

    send(client, "안녕")

    answered = client.get(status_url(key)).json()
    assert (answered["turn"]["status"], answered["stored"]["events"]) == ("done", 2)
    assert (events(people), heard, ai.steps) == (2, ["안녕"], ["embed", "embed", "judge"])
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

    key = left_behind(client, asked, "민수")
    ai.during = no_embedding
    send(client, "안녕")
    failed = client.get(status_url(key)).json()["turn"]
    ai.during = lambda step: None
    rows("UPDATE pending_questions SET created_at = now() - interval '30 hours' WHERE user_id = :u", u=client.user_id)

    retried = [retry(client, key), retry(client, key)]

    assert (failed["status"], failed["error"]) == ("failed", "internal_error")
    assert [(resp.status_code, resp.json()["turn"]["status"]) for resp in retried] == [(200, "done")] * 2
    assert events(people) == 2
