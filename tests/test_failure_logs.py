from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from sqlalchemy.exc import OperationalError

from app.agent.propose import FakeProposer
from app.api.deps import get_embedder, get_judge, get_proposer, get_session
from app.briefing.compose import composer_from_env
from app.briefing.run import run_briefings
from app.db.models import PersonFact, Schedule
from app.er.judge import FakeJudge
from app.main import create_app
from app.memory.hooks import after_record
from tests.auth_helpers import logged_in_client, make_ctx
from tests.fake_openai_server import Failure, fake_openai_env
from tests.test_llm_fallback_paths import NOW, OPENAI_DEFAULT_MODEL, _seed_person

pytestmark = pytest.mark.dbtest

QUERY = "팀장님 어떤 분이었지?"
SECRET = "민수가 이혼했대"


@pytest.fixture()
def broken_openai(monkeypatch):
    with fake_openai_env(monkeypatch) as server:
        server.failures[OPENAI_DEFAULT_MODEL] = Failure(500)
        yield server


@pytest.fixture()
def app_and_client(db_session, fake_embedder):
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_embedder] = lambda: fake_embedder
    return app, logged_in_client(app, db_session)


def _warnings(caplog) -> list[dict]:
    return [
        {"message": r.message, **r.fields}
        for r in caplog.records
        if r.levelno >= logging.WARNING and hasattr(r, "fields")
    ]


def _ai_failure(step: str) -> dict:
    return {"message": "step_failed", "step": step, "error_type": "JudgeUnavailable", "code": "api_error"}


def test_chat_during_an_ai_outage_logs_a_warning(broken_openai, app_and_client, caplog):
    _app, client = app_and_client

    resp = client.post("/chat", json={"utterance": SECRET})

    assert resp.status_code == 200
    assert _warnings(caplog) == [_ai_failure("turn")]
    assert SECRET not in caplog.text


def test_judge_failure_logs_a_warning(broken_openai, app_and_client, db_session, fake_embedder, caplog):
    app, client = app_and_client
    _seed_person(db_session, fake_embedder)
    app.dependency_overrides[get_proposer] = lambda: FakeProposer(
        table={QUERY: [{"name": "search_person", "args": {"query": "팀장"}}]}, intents={QUERY: "query"}
    )

    client.post("/chat", json={"utterance": QUERY})

    assert _warnings(caplog) == [_ai_failure("judge")]


def test_query_answer_failure_logs_a_warning(broken_openai, app_and_client, db_session, fake_embedder, caplog):
    app, client = app_and_client
    person = _seed_person(db_session, fake_embedder, events=3)
    db_session.add(PersonFact(person_id=person.id, key="hobby", value="등산", confidence=0.9))
    db_session.flush()
    app.dependency_overrides[get_proposer] = lambda: FakeProposer(
        table={QUERY: [{"name": "search_person", "args": {"query": "팀장"}}]}, intents={QUERY: "query"}
    )
    app.dependency_overrides[get_judge] = lambda: FakeJudge(table={person.id: 0.95})

    client.post("/chat", json={"utterance": QUERY})

    assert _warnings(caplog) == [_ai_failure("query_answer")]


def test_promotion_failure_logs_a_warning(broken_openai, db_session, fake_embedder, caplog):
    person = _seed_person(db_session, fake_embedder, events=5)

    after_record(make_ctx(db_session, now=lambda: NOW), [person.id], None)

    assert _warnings(caplog) == [_ai_failure("memory_promote")]


def _due_schedule(db_session, fake_embedder) -> None:
    person = _seed_person(db_session, fake_embedder, user_id="failure-log-user", events=2)
    db_session.add(Schedule(person_id=person.id, title="저녁", scheduled_at=NOW + timedelta(hours=3)))
    db_session.flush()


def test_briefing_written_without_ai_logs_a_warning(broken_openai, db_session, fake_embedder, caplog):
    _due_schedule(db_session, fake_embedder)
    ctx = make_ctx(db_session, "failure-log-user", now=lambda: NOW)

    result = run_briefings(ctx, composer=composer_from_env(), trigger="manual")

    assert [item["composer"] for item in result.briefings] == ["template"]
    assert _warnings(caplog) == [_ai_failure("briefing_compose")]


def test_a_skipped_briefing_logs_the_error_type_only(db_session, fake_embedder, caplog):
    class BrokenComposer:
        def compose(self, briefing_input):
            raise OperationalError(SECRET, {}, Exception(SECRET))

    _due_schedule(db_session, fake_embedder)
    ctx = make_ctx(db_session, "failure-log-user", now=lambda: NOW)

    result = run_briefings(ctx, composer=BrokenComposer(), trigger="manual")

    assert [item["reason"] for item in result.skipped] == ["OperationalError"]
    assert _warnings(caplog) == [
        {"message": "step_failed", "step": "briefing_compose", "error_type": "OperationalError", "code": None}
    ]
    assert SECRET not in caplog.text
