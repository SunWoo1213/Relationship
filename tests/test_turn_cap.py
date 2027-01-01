from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest

from app.agent import LoopError
from app.db.session import SessionLocal
from tests.auth_helpers import committed_login
from tests.chat_client import press, send
from tests.live_server import cookie_header, serve
from tests.test_answer_turns import WITH_HAJUN
from tests.test_answer_turns import asked as asked
from tests.test_answer_turns import heard as heard
from tests.test_chat_turns import ATE, Pause, events, fail_with, messages_of, status_url, turns_of
from tests.test_promotion_after_chat import meal, propose, wait_until
from tests.test_turn_retry import retry
from tests.test_turns import account_held_by_someone_else
from tests.test_turns import ai as ai
from tests.test_turns import app as app
from tests.test_turns import client as client
from tests.test_turns import people as people

pytestmark = pytest.mark.dbtest

MAX_OPEN = 6
TOO_MANY = (429, {"detail": {"code": "too_many_waiting"}})


@pytest.fixture(autouse=True)
def lunch(app):
    propose(app, {ATE: [meal("민수")], "안녕": []})


@contextmanager
def paused(ai):
    pause = Pause(ai)
    try:
        yield
    finally:
        pause.release.set()


def open_turns(user_id):
    return sum(status in ("queued", "running") for status, *_ in turns_of(user_id))


def fill(pool, http, user_id):
    sent = [pool.submit(send, http, ATE) for _ in range(MAX_OPEN)]
    wait_until(lambda: open_turns(user_id) == MAX_OPEN)
    return sent


def finished_turns(user_id):
    wait_until(lambda: open_turns(user_id) == 0)
    return [status for status, *_ in turns_of(user_id)]


def said(resp):
    return resp.status_code, resp.json()


def test_twenty_messages_at_once_let_in_exactly_six_and_the_six_are_never_refused(app, client, ai, people):
    keys = [uuid.uuid4() for _ in range(20)]

    with serve(app, client.cookies) as http, ThreadPoolExecutor(20) as pool:
        with paused(ai):
            sent = {key: pool.submit(send, http, ATE, key) for key in keys}
            wait_until(lambda: sum(one.done() for one in sent.values()) == 19)
            refused = {key for key in keys if sent[key].done() and sent[key].result().status_code == 429}
            accepted = [key for key in keys if key not in refused]
            sent_again = [send(http, ATE, key).status_code for key in accepted]
            unknown = {http.get(status_url(key)).status_code for key in refused}
        answers = [said(sent[key].result(30)) for key in refused]
        told = sorted(sent[key].result(30).status_code for key in accepted)
        finished = finished_turns(client.user_id)
        one_more = send(http, "안녕").json()["turn"]["status"]

    assert answers == [TOO_MANY] * 14
    assert (sent_again, unknown) == ([202] * MAX_OPEN, {404})
    assert told == [200] + [202] * (MAX_OPEN - 1)
    assert (finished, events(people), one_more) == (["done"] * MAX_OPEN, MAX_OPEN, "done")
    assert len(turns_of(client.user_id)) == MAX_OPEN + 1


def test_a_chip_answer_is_refused_the_same_way_and_the_question_stays_open(app, client, ai, people, asked):
    propose(app, {ATE: [meal("민수")]})

    with serve(app, client.cookies) as http, ThreadPoolExecutor(MAX_OPEN) as pool:
        with paused(ai):
            fill(pool, http, client.user_id)
            refused = press(http, asked["question_id"], "민수")
            still_open = [question["question_id"] for question in http.get("/questions/pending").json()]
        finished_turns(client.user_id)
        answered = press(http, asked["question_id"], "민수").json()["turn"]["status"]

    assert (said(refused), still_open, answered) == (TOO_MANY, [asked["question_id"]], "done")
    words = [content for role, content in messages_of(client.user_id) if role == "user"]
    assert words == [WITH_HAJUN] + [ATE] * MAX_OPEN + ["민수"]


def test_a_waiting_chip_answer_counts_as_one_of_the_six(app, client, ai, people, asked):
    propose(app, {ATE: [meal("민수")]})

    with serve(app, client.cookies) as http, ThreadPoolExecutor(MAX_OPEN) as pool:
        with paused(ai):
            for _ in range(MAX_OPEN - 1):
                pool.submit(send, http, ATE)
            wait_until(lambda: open_turns(client.user_id) == MAX_OPEN - 1)
            pool.submit(press, http, asked["question_id"], "민수")
            wait_until(lambda: open_turns(client.user_id) == MAX_OPEN)
            refused = send(http, ATE)
        finished = finished_turns(client.user_id)

    assert (said(refused), finished) == (TOO_MANY, ["done"] * (1 + MAX_OPEN))


def test_trying_a_failed_message_again_is_not_counted(app, client, ai, people):
    failed = uuid.uuid4()
    fail_with(app, LoopError("boom"))
    send(client, ATE, failed)
    propose(app, {ATE: [meal("민수")]})

    with serve(app, client.cookies) as http, ThreadPoolExecutor(MAX_OPEN + 1) as pool:
        with paused(ai):
            fill(pool, http, client.user_id)
            told = retry(http, failed).status_code
            waiting = open_turns(client.user_id)
        finished = finished_turns(client.user_id)

    assert (told, waiting) == (202, MAX_OPEN + 1)
    assert finished == ["done"] * (MAX_OPEN + 1)


def test_someone_holding_the_account_row_delays_neither_the_count_nor_other_accounts(app, client, ai, people):
    with (
        committed_login(app, SessionLocal) as stranger,
        serve(app, client.cookies) as http,
        ThreadPoolExecutor(MAX_OPEN) as pool,
    ):
        with account_held_by_someone_else(client.user_id):
            fill(pool, http, client.user_id)
            refused = send(http, ATE)
            theirs = send(http, "안녕", headers=cookie_header(stranger.cookies)).json()["turn"]["status"]
        finished = finished_turns(client.user_id)

    assert (said(refused), theirs, finished) == (TOO_MANY, "done", ["done"] * MAX_OPEN)
