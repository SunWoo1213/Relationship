from __future__ import annotations

import json
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest
from psycopg.errors import LockNotAvailable
from sqlalchemy.exc import OperationalError

from app import turns
from app.agent import run_turn
from app.api.deps import get_embedder, get_judge
from app.db.session import SessionLocal, session_scope
from app.er.judge import FakeJudge, JudgeUnavailable
from app.jobs import store
from app.main import create_app
from app.settings import LIMITS
from tests.auth_helpers import committed_login
from tests.job_helpers import rows
from tests.live_server import serve
from tests.test_promotion_after_chat import add_person, meal, propose, update
from tests.test_request_log import log_text as log_text

pytestmark = pytest.mark.dbtest

OPEN_TRANSACTIONS = (
    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
    " AND pid <> pg_backend_pid() AND state LIKE 'idle in transaction%'"
)


class Ai:
    def __init__(self, embedder, during=lambda step: None) -> None:
        self.embedder = embedder
        self.during = during
        self.chosen: dict[str, int] = {}
        self.steps: list[str] = []

    def embed(self, texts):
        self.steps.append("embed")
        self.during("embed")
        return self.embedder(texts)

    def judge(self, mention, utterance, candidates):
        self.steps.append("judge")
        self.during("judge")
        sure_of = {self.chosen[mention]: 0.95} if mention in self.chosen else {}
        return FakeJudge(table=sure_of).judge(mention, utterance, candidates)


@pytest.fixture
def ai(fake_embedder):
    return Ai(fake_embedder)


@pytest.fixture
def app(ai):
    app = create_app()
    app.dependency_overrides[get_embedder] = lambda: ai.embed
    app.dependency_overrides[get_judge] = lambda: ai
    return app


@pytest.fixture
def client(app, db_engine):
    user_id = f"turn-{uuid.uuid4().hex[:12]}"
    with committed_login(app, SessionLocal, user_id, raise_server_exceptions=False) as logged_in:
        logged_in.user_id = user_id
        yield logged_in
        rows("DELETE FROM agent_traces WHERE session_id = :s", s=f"chat:{user_id}")
        rows("DELETE FROM pending_questions WHERE user_id = :u", u=user_id)
        rows("DELETE FROM persons WHERE user_id = :u", u=user_id)


@pytest.fixture
def people(client, ai, fake_embedder):
    ai.chosen = {name: add_person(client.user_id, name, fake_embedder) for name in ("민수", "지훈")}
    return ai.chosen


def open_transactions():
    return rows(OPEN_TRANSACTIONS)[0][0]


def test_a_chat_holds_no_transaction_while_any_ai_call_runs(app, client, ai, people):
    seen = []
    ai.during = lambda step: seen.append((step, open_transactions()))
    propose(app, {"같이 먹었어": [meal("민수"), meal("지훈"), update("민수", new_alias="곰돌이")]})

    resp = client.post("/chat", json={"utterance": "같이 먹었어"})

    assert (resp.status_code, resp.json()["stored"]["events"]) == (200, 2)
    assert seen == [("embed", 0), ("judge", 0), ("embed", 0), ("judge", 0), ("embed", 0)]


def test_a_chip_answer_holds_no_transaction_while_any_ai_call_runs(app, client, ai, people):
    propose(app, {"셋이 먹었어": [meal("하준"), meal("지훈")]})
    asked = client.post("/chat", json={"utterance": "셋이 먹었어"}).json()["pending_question"]
    seen = []
    ai.during = lambda step: seen.append((step, open_transactions()))

    resp = client.post(f"/answers/{asked['question_id']}", json={"answer": "민수"})

    assert (resp.status_code, resp.json()["stored"]["events"]) == (200, 2)
    assert seen == [("embed", 0), ("embed", 0), ("judge", 0)]


def test_other_requests_are_answered_while_more_chats_than_request_slots_wait_for_the_ai(app, client, ai, people):
    release, inside = threading.Event(), threading.Semaphore(0)

    def hold(step):
        if step == "embed":
            inside.release()
            assert release.wait(30)

    ai.during = hold
    chats = LIMITS.request_slots + 5
    propose(app, {f"{n}번째 점심": [meal("민수")] for n in range(chats)})

    with serve(app, client.cookies) as http, ThreadPoolExecutor(chats) as pool:
        try:
            sent = [pool.submit(http.post, "/chat", json={"utterance": f"{n}번째 점심"}) for n in range(chats)]
            held = all(inside.acquire(timeout=10) for _ in range(chats))
            meanwhile = [http.get(path, timeout=3).status_code for path in ("/health", "/persons")]
        finally:
            release.set()
        statuses = Counter(chat.result().status_code for chat in sent)

    assert held
    assert meanwhile == [200, 200]
    assert statuses == {200: chats}


def test_a_failed_embedding_half_way_saves_nothing(app, client, ai, people):
    def fail_for_the_second_person(step):
        if ai.steps.count("embed") == 2:
            raise ConnectionError

    ai.during = fail_for_the_second_person
    propose(app, {"같이 먹었어": [meal("민수"), meal("지훈")]})

    resp = client.post("/chat", json={"utterance": "같이 먹었어"})

    assert resp.status_code == 500
    assert rows("SELECT count(*) FROM chat_messages WHERE user_id = :u", u=client.user_id) == [(0,)]
    assert rows("SELECT count(*) FROM agent_traces WHERE session_id = :s", s=f"chat:{client.user_id}") == [(0,)]


def test_a_turn_that_ran_several_times_leaves_one_record_of_each_step_and_logs_each_ai_call_once(
    app, client, ai, people, log_text
):
    propose(app, {"같이 먹었어": [meal("민수"), meal("지훈")]})

    resp = client.post("/chat", json={"utterance": "같이 먹었어"})

    steps = rows("SELECT step FROM agent_traces WHERE session_id = :s", s=f"chat:{client.user_id}")
    assert Counter(step for (step,) in steps) >= Counter({"loop_extract": 1, "er_resolve": 2})
    assert len(resp.json()["trace_ids"]) == len(set(resp.json()["trace_ids"]))
    assert Counter(step for (step,) in steps)["loop_extract"] == 1
    lines = [json.loads(line) for line in log_text().splitlines()]
    calls = [line for line in lines if line["message"] == "ai_call"]
    assert [line["step"] for line in calls] == ["propose", "embed", "judge", "embed", "judge"]
    assert {line["request_id"] for line in calls} == {resp.headers["X-Request-ID"]}
    assert {line["user_id"] for line in calls} == {client.user_id}


def test_a_judge_that_times_out_is_logged_as_one_call_with_its_reason(app, client, ai, people, log_text):
    def time_out(step):
        if step == "judge":
            raise JudgeUnavailable("timeout")

    ai.during = time_out
    propose(app, {"먹었어": [meal("민수")]})

    resp = client.post("/chat", json={"utterance": "먹었어"})

    assert resp.json()["pending_question"]["kind"] == "identity"
    lines = [json.loads(line) for line in log_text().splitlines()]
    assert [(line["message"], line["code"]) for line in lines if line.get("step") == "judge"] == [
        ("ai_call", "timeout"),
        ("step_failed", "timeout"),
    ]


def test_an_alias_written_meanwhile_does_not_make_a_chat_ask_the_judge_again(app, client, ai, people):
    def someone_adds_an_alias(step):
        if step == "judge":
            rows(
                "INSERT INTO person_aliases (person_id, alias, source) VALUES (:p, :a, 'system')",
                p=people["민수"],
                a=f"별명{len(ai.steps)}",
            )

    ai.during = someone_adds_an_alias
    propose(app, {"먹었어": [meal("민수")]})

    resp = client.post("/chat", json={"utterance": "먹었어"})

    assert (resp.status_code, resp.json()["stored"]["events"]) == (200, 1)
    assert ai.steps == ["embed", "judge"]


def test_a_person_changed_meanwhile_makes_a_chat_ask_the_judge_again(app, client, ai, people):
    def someone_renames_the_person_once(step):
        if ai.steps == ["embed", "judge"]:
            rows("UPDATE persons SET display_name = '김민수' WHERE id = :p", p=people["민수"])

    ai.during = someone_renames_the_person_once
    propose(app, {"먹었어": [meal("민수")]})

    resp = client.post("/chat", json={"utterance": "먹었어"})

    assert (resp.status_code, resp.json()["stored"]["events"]) == (200, 1)
    assert ai.steps == ["embed", "judge", "judge"]


def test_a_chat_whose_answers_never_stop_going_stale_is_told_to_retry_and_saves_nothing(app, client, ai, people):
    def someone_keeps_renaming_the_person(step):
        rows("UPDATE persons SET display_name = :n WHERE id = :p", n=f"민수{len(ai.steps)}", p=people["민수"])

    ai.during = someone_keeps_renaming_the_person
    propose(app, {"먹었어": [meal("민수")]})

    resp = client.post("/chat", json={"utterance": "먹었어"})

    assert (resp.status_code, resp.json()) == (503, {"detail": {"code": "busy"}})
    assert rows("SELECT count(*) FROM chat_messages WHERE user_id = :u", u=client.user_id) == [(0,)]


@contextmanager
def account_held_by_someone_else(user_id):
    with session_scope() as holder:
        store.lock_account(holder, user_id)
        yield


def test_chats_waiting_for_one_account_do_not_hold_up_other_accounts(app, client, ai, people):
    waiting = LIMITS.turn_connections + 2
    propose(app, {"먹었어": [meal("민수")], "안녕": []})

    with committed_login(app, SessionLocal) as stranger, ThreadPoolExecutor(waiting + 1) as pool:
        with account_held_by_someone_else(client.user_id):
            sent = [pool.submit(client.post, "/chat", json={"utterance": "먹었어"}) for _ in range(waiting)]
            time.sleep(1)
            strangers = pool.submit(stranger.post, "/chat", json={"utterance": "안녕"}).result(5)
            still_waiting = [chat.done() for chat in sent]
        statuses = Counter(chat.result().status_code for chat in sent)

    assert strangers.status_code == 200
    assert still_waiting == [False] * waiting
    assert statuses == {200: waiting}


def test_a_chat_that_waited_for_a_lock_keeps_the_answers_it_already_has(app, client, ai, people):
    let_go = threading.Event()

    def hold_the_account():
        with account_held_by_someone_else(client.user_id):
            held.set()
            let_go.wait(10)

    held = threading.Event()
    propose(app, {"먹었어": [meal("민수")]})
    with ThreadPoolExecutor(1) as pool:

        def hold_while_the_judge_thinks(step):
            if step == "judge":
                pool.submit(hold_the_account)
                assert held.wait(10)
                threading.Timer(0.5, let_go.set).start()

        ai.during = hold_while_the_judge_thinks
        resp = client.post("/chat", json={"utterance": "먹었어"})

    assert (resp.status_code, resp.json()["stored"]["events"]) == (200, 1)
    assert ai.steps == ["embed", "judge"]


def test_a_chat_that_waits_too_long_for_a_lock_is_told_to_retry_and_saves_nothing(
    app, client, ai, people, monkeypatch
):
    monkeypatch.setattr(turns, "LIMITS", LIMITS._replace(db_lock_timeout_ms=300))
    propose(app, {"먹었어": [meal("민수")]})

    with account_held_by_someone_else(client.user_id):
        started = time.monotonic()
        resp = client.post("/chat", json={"utterance": "먹었어"})
        waited = time.monotonic() - started

    assert (resp.status_code, resp.json()) == (503, {"detail": {"code": "busy"}})
    assert resp.headers["Retry-After"]
    assert waited < 3
    assert rows("SELECT count(*) FROM chat_messages WHERE user_id = :u", u=client.user_id) == [(0,)]


def test_a_chip_pressed_twice_while_the_ai_thinks_is_saved_once(app, client, ai, people):
    propose(app, {"둘이 먹었어": [meal("하준"), meal("지훈")]})
    asked = client.post("/chat", json={"utterance": "둘이 먹었어"}).json()["pending_question"]
    both_are_asking = threading.Barrier(2)
    ai.during = lambda step: both_are_asking.wait(10) if step == "judge" else None

    def press():
        return client.post(f"/answers/{asked['question_id']}", json={"answer": "민수"})

    with ThreadPoolExecutor(2) as pool:
        pressed = [future.result(20) for future in [pool.submit(press), pool.submit(press)]]

    assert sorted(resp.status_code for resp in pressed) == [200, 409]
    (refused,) = [resp for resp in pressed if resp.status_code == 409]
    assert refused.json()["detail"]["code"] == "already_answered"
    assert rows("SELECT count(*) FROM events WHERE person_id = ANY(:p)", p=list(people.values())) == [(2,)]


def test_a_judge_failure_is_logged_once_even_when_the_chat_runs_again_for_a_lock(
    app, client, ai, people, log_text, monkeypatch
):
    def time_out(step):
        if step == "judge":
            raise JudgeUnavailable("timeout")

    def lose_the_lock_once(*args, **kwargs):
        done = run_turn(*args, **kwargs)
        runs.append(done)
        if len(runs) == 1:
            raise OperationalError("", {}, LockNotAvailable())
        return done

    runs = []
    monkeypatch.setattr("app.api.routes.run_turn", lose_the_lock_once)
    ai.during = time_out
    propose(app, {"먹었어": [meal("민수")]})

    resp = client.post("/chat", json={"utterance": "먹었어"})

    lines = [json.loads(line) for line in log_text().splitlines()]
    assert (resp.status_code, len(runs)) == (200, 2)
    assert [line["step"] for line in lines if line["message"] == "step_failed"] == ["judge"]
