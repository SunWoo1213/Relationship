from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.exc import OperationalError

from app.agent.loop import run_turn
from app.agent.propose import FakeProposer
from app.api.deps import get_embedder, get_judge, get_proposer
from app.db.session import SessionLocal, session_scope
from app.er.judge import FakeJudge
from app.jobs import store, work
from app.main import create_app
from app.tools.context import ToolContext
from tests.auth_helpers import committed_login
from tests.chat_client import send
from tests.fake_openai_server import fake_openai_env
from tests.job_helpers import NOW, JobTitleExtractor, add_events, claimed, create_person, rows
from tests.live_server import serve

pytestmark = pytest.mark.dbtest

WAITING_FOR_A_LOCK = (
    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
)


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app, db_engine, fake_embedder):
    rows("DELETE FROM jobs")
    app.dependency_overrides[get_embedder] = lambda: fake_embedder
    user_id = f"after-{uuid.uuid4().hex[:12]}"
    with committed_login(app, SessionLocal, user_id) as logged_in:
        logged_in.user_id = user_id
        yield logged_in
        rows("DELETE FROM agent_traces WHERE session_id = :s", s=f"chat:{user_id}")
        rows("DELETE FROM pending_questions WHERE user_id = :u", u=user_id)
        rows("DELETE FROM persons WHERE user_id = :u", u=user_id)


@pytest.fixture
def person(client, fake_embedder):
    return add_person(client.user_id, "민수", fake_embedder)


def add_person(user_id, name, embedder):
    person_id = create_person(user_id)
    rows("UPDATE persons SET display_name = :n WHERE id = :p", n=name, p=person_id)
    rows(
        "INSERT INTO person_aliases (person_id, alias, source, embedding) VALUES (:p, :n, 'system', CAST(:e AS vector))",
        p=person_id,
        n=name,
        e=str(embedder([name])[0]),
    )
    return person_id


def meal(name):
    args = {"person": name, "type": "meal", "content": "점심", "occurred_at": NOW.isoformat()}
    return {"name": "add_event", "args": args}


def update(name, **args):
    return {"name": "update_person", "args": {"person": name, **args}}


def propose(app, table):
    app.dependency_overrides[get_proposer] = lambda: FakeProposer(table=table)


def wait_until(ready):
    deadline = time.monotonic() + 10
    while not ready():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_the_fifth_story_queues_a_job_and_asks_the_ai_nothing(app, client, person, monkeypatch):
    add_events(person, 4)
    propose(app, {"또 먹었어": [meal("민수")]})
    app.dependency_overrides[get_judge] = lambda: FakeJudge(table={person: 0.95})

    with fake_openai_env(monkeypatch) as ai:
        resp = send(client, "또 먹었어")

    assert (resp.status_code, resp.json()["stored"]["events"]) == (200, 1)
    assert ai.requests == []
    assert rows("SELECT kind, person_id, status FROM jobs") == [("promote", person, "queued")]


def test_a_fact_saved_by_a_chat_that_has_not_finished_is_not_overwritten(client, person, fake_embedder, monkeypatch):
    add_events(person, 5)
    monkeypatch.setattr(work, "extractor_from_env", lambda: JobTitleExtractor())
    with ThreadPoolExecutor(1) as pool, session_scope() as chat:
        store.lock_account(chat, client.user_id)
        run_turn(
            ToolContext(session=chat, session_id=f"chat:{client.user_id}", user_id=client.user_id, embedder=fake_embedder),
            "민수 의사래",
            proposer=FakeProposer(table={"민수 의사래": [update("민수", facts=[{"key": "job", "value": "의사"}])]}),
            judge=FakeJudge(table={person: 0.95}),
        )
        promotion = pool.submit(work.run, claimed(), session_scope)
        wait_until(lambda: rows(WAITING_FOR_A_LOCK) == [(1,)])
        chat.commit()
        promotion.result(timeout=10)

    assert rows("SELECT value FROM person_facts WHERE person_id = :p AND key = 'job'", p=person) == [("의사·회사원",)]


def account_is_locked(user_id):
    try:
        rows("SELECT 1 FROM users WHERE id = :u FOR NO KEY UPDATE NOWAIT", u=user_id)
    except OperationalError:
        return True
    return False


def test_the_account_is_locked_while_saving_but_not_while_an_alias_is_embedded(
    app, client, person, fake_embedder, monkeypatch
):
    seen, saving = [], []

    def embed(texts):
        seen.append((texts, account_is_locked(client.user_id)))
        return fake_embedder(texts)

    def save(ctx, *args, **kwargs):
        turn = run_turn(ctx, *args, **kwargs)
        saving.append(account_is_locked(client.user_id))
        return turn

    monkeypatch.setattr("app.chat.work.run_turn", save)
    app.dependency_overrides[get_embedder] = lambda: embed
    app.dependency_overrides[get_judge] = lambda: FakeJudge(table={person: 0.95})
    propose(app, {"민수 별명은 곰돌이": [update("민수", new_alias=" 곰돌이 ")]})

    resp = send(client, "민수 별명은 곰돌이")

    assert resp.status_code == 200
    assert saving == [True]
    assert seen[-1] == (["곰돌이"], False)
    assert not any(locked for _, locked in seen)
    assert rows(
        "SELECT embedding IS NOT NULL FROM person_aliases WHERE person_id = :p AND alias = '곰돌이'", p=person
    ) == [(True,)]


def test_two_chats_that_write_the_same_alias_are_both_saved(app, client, fake_embedder):
    def everyone_is_similar(texts):
        return fake_embedder(["같은 말"] * len(texts))

    app.dependency_overrides[get_embedder] = lambda: everyone_is_similar
    minsu, jihun = (add_person(client.user_id, name, everyone_is_similar) for name in ("민수", "지훈"))
    first_is_at_its_second_person, second_is_waiting = threading.Event(), threading.Event()

    class Judge:
        def judge(self, mention, utterance, candidates):
            if mention == "지훈":
                first_is_at_its_second_person.set()
                assert second_is_waiting.wait(10)
            picked = jihun if mention == "지훈" else minsu
            return FakeJudge(table={picked: 0.95}).judge(mention, utterance, candidates)

    app.dependency_overrides[get_judge] = Judge
    propose(app, {"첫째": [meal("곰돌이"), meal("지훈")], "둘째": [update("민수", new_alias="곰돌이")]})

    with serve(app, client.cookies) as http, ThreadPoolExecutor(2) as pool:
        first = pool.submit(send, http, "첫째")
        assert first_is_at_its_second_person.wait(10)
        second = pool.submit(send, http, "둘째")
        wait_until(lambda: rows("SELECT count(*) FROM turns WHERE user_id = :u", u=client.user_id) == [(2,)])
        second_is_waiting.set()
        statuses = [first.result(20).status_code, second.result(20).status_code]
        wait_until(lambda: rows("SELECT status FROM turns WHERE user_id = :u", u=client.user_id) == [("done",)] * 2)

    assert statuses == [200, 202]
    assert rows("SELECT person_id FROM events ORDER BY person_id") == [(minsu,), (jihun,)]
    assert rows("SELECT count(*) FROM person_aliases WHERE alias = '곰돌이'") == [(1,)]
