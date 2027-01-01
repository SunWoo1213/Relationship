from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import turns as turn_pool
from app.db.session import SessionLocal
from app.settings import LIMITS
from tests.auth_helpers import committed_login
from tests.chat_client import send
from tests.job_helpers import rows
from tests.live_server import cookie_header, serve
from tests.test_chat_turns import ATE, answer_to
from tests.test_promotion_after_chat import meal, propose, wait_until
from tests.test_turn_cap import paused
from tests.test_turns import ai as ai
from tests.test_turns import app as app
from tests.test_turns import client as client
from tests.test_turns import people as people

pytestmark = pytest.mark.dbtest


@pytest.fixture(autouse=True)
def lunch(app):
    propose(app, {ATE: [meal("민수")], "안녕": []})


def stored_words(key):
    sql = "SELECT m.content FROM chat_messages m JOIN turns t ON t.id = m.turn_id WHERE t.request_key = :k"
    return [words for (words,) in rows(sql, k=key)]


def test_messages_are_received_while_every_ai_thread_is_taken(app, client, ai, people, monkeypatch):
    monkeypatch.setattr(turn_pool, "LIMITS", LIMITS._replace(turn_threads=1))
    turn_pool.add_turns(app)
    mine, theirs = uuid.uuid4(), uuid.uuid4()

    with (
        committed_login(app, SessionLocal) as stranger,
        serve(app, client.cookies) as http,
        ThreadPoolExecutor(2) as pool,
    ):
        cookies = cookie_header(stranger.cookies)
        with paused(ai):
            pool.submit(send, http, ATE, mine)
            wait_until(lambda: ai.steps == ["embed"])
            sent = pool.submit(send, http, "안녕", theirs, cookies)
            wait_until(lambda: stored_words(theirs) == ["안녕"])
            again = [send(http, ATE, mine), send(http, "안녕", theirs, cookies)]
            still_waiting = not sent.done()
        answered = [answer_to(http, mine), sent.result(20).json()]

    assert [(resp.status_code, resp.json()["turn"]["status"]) for resp in again] == [(202, "running"), (202, "queued")]
    assert still_waiting
    assert [answer["turn"]["status"] for answer in answered] == ["done", "done"]
