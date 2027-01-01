from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from app import admission
from app import turns as turn_pool
from app.db.session import SessionLocal
from app.settings import LIMITS
from tests.auth_helpers import committed_login
from tests.chat_client import send
from tests.job_helpers import rows
from tests.live_server import cookie_header, serve
from tests.test_admission import Holding
from tests.test_chat_turns import ATE, Pause, answer_to, events, fail_with, status_url, turns_of
from tests.test_promotion_after_chat import meal, propose, wait_until
from tests.test_turn_cap import paused
from tests.test_turn_retry import retry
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


@pytest.fixture
def short_wait(monkeypatch):
    monkeypatch.setattr("app.api.chat.LIMITS", LIMITS._replace(turn_answer_wait_seconds=0.3))


def test_a_message_the_ai_is_slow_on_is_told_to_ask_later_and_finishes_by_itself(client, ai, people, short_wait):
    key = uuid.uuid4()

    with paused(ai):
        told = send(client, ATE, key)
        looked_up = client.get(status_url(key)).json()
    answered = answer_to(client, key)

    assert (told.status_code, told.headers["Retry-After"], told.json()) == (202, "1", looked_up)
    assert (looked_up["turn"]["status"], looked_up["reply"]) == ("running", None)
    assert (answered["turn"]["status"], answered["stored"]["events"]) == ("done", 1)
    assert (events(people), ai.steps) == (1, ["embed", "judge"])
    assert turns_of(client.user_id) == [("done", None, 1, 3)]


def test_a_retry_the_ai_is_slow_on_is_told_to_ask_later(app, client, ai, people, short_wait):
    key = uuid.uuid4()
    fail_with(app, KeyError())
    send(client, ATE, key)
    propose(app, {ATE: [meal("민수")]})

    with paused(ai):
        told = retry(client, key)

    assert (told.status_code, told.headers["Retry-After"], told.json()["reply"]) == (202, "1", None)
    assert answer_to(client, key)["turn"]["status"] == "done"


def test_someone_waiting_for_an_answer_when_the_server_stops_is_told_to_ask_later(app, client, ai, people, short_wait):
    key = uuid.uuid4()
    pause = Pause(ai)

    with ThreadPoolExecutor(1) as pool:
        with serve(app, client.cookies, seconds_to_stop=1) as http:
            waiting = httpx.Client(base_url=http.base_url, headers=http.headers)
            sent = pool.submit(send, waiting, ATE, key)
            assert pause.reached.wait(10)
            threading.Timer(1.5, pause.release.set).start()
        told = sent.result(0)

    assert (told.status_code, told.headers["Retry-After"]) == (202, "1")
    assert client.get(status_url(key)).json()["turn"]["status"] == "done"


def test_an_answer_can_be_fetched_while_every_request_slot_is_taken(app, client, ai, people, monkeypatch):
    monkeypatch.setattr(admission, "LIMITS", LIMITS._replace(request_slots=1, admission_wait_seconds=0.2))
    admission.add_lanes(app)
    key = uuid.uuid4()
    send(client, ATE, key)
    holding = Holding(app)

    with serve(app, client.cookies) as http, ThreadPoolExecutor(1) as pool:
        try:
            pool.submit(http.get, "/_hold")
            holding.wait_until_inside(1)
            others = http.get("/persons")
            fetched = http.get(status_url(key))
        finally:
            holding.release.set()

    assert (others.status_code, fetched.status_code) == (503, 200)
    assert fetched.json()["turn"]["status"] == "done"
