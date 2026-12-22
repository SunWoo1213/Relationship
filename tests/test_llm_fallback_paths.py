from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.agent.propose import FakeProposer
from app.api.deps import get_embedder, get_judge, get_proposer, get_session
from app.api.routes import _LOOP_ERROR_REPLY
from app.briefing.compose import composer_from_env
from app.briefing.run import run_briefings
from app.briefing.types import BRIEFING_TRACE_TOOL_NAME, STEP_BRIEFING_COMPOSE
from app.db.models import ALIAS_SOURCES, AgentTrace, Event, Person, PersonAlias, PersonFact, Schedule
from app.er.judge import FakeJudge
from app.main import create_app
from app.memory.hooks import after_record
from app.memory.types import STEP_MEMORY_ERROR
from app.settings import OPENAI_DEFAULT_MODEL
from tests.auth_helpers import logged_in_client, make_ctx
from tests.fake_openai_server import Failure, answering_model, fake_openai_env

pytestmark = pytest.mark.dbtest

CHAT_SESSION = "chat:local"
NOW = datetime(2026, 12, 22, 4, 0, 0, tzinfo=timezone.utc)
CALL_KEYS = {"model", "requested_model", "fallback_used", "primary_error", "elapsed_ms"}
FALLBACK_MODEL = "gpt-5.6-luna"


def _rows(db_session, step: str, session_id: str | None = None) -> list[AgentTrace]:
    query = select(AgentTrace).where(AgentTrace.step == step).order_by(AgentTrace.id)
    if session_id is not None:
        query = query.where(AgentTrace.session_id == session_id)
    return list(db_session.execute(query).scalars().all())


def _assert_answered_without_fallback(llm: dict) -> None:
    assert CALL_KEYS <= set(llm)
    assert llm["requested_model"] == OPENAI_DEFAULT_MODEL
    assert llm["model"] == answering_model(OPENAI_DEFAULT_MODEL)
    assert llm["fallback_used"] is False
    assert llm["primary_error"] is None
    assert isinstance(llm["elapsed_ms"], int)
    assert llm["elapsed_ms"] >= 0


def _assert_answered_by_fallback(llm: dict) -> None:
    assert CALL_KEYS <= set(llm)
    assert llm["requested_model"] == OPENAI_DEFAULT_MODEL
    assert llm["model"] == answering_model(FALLBACK_MODEL)
    assert llm["fallback_used"] is True
    assert llm["primary_error"] == "api_error"
    assert isinstance(llm["elapsed_ms"], int)
    assert llm["elapsed_ms"] >= 0


def _seed_person(db_session, fake_embedder, *, user_id: str = "local", events: int = 0) -> Person:
    person = Person(user_id=user_id, display_name="김민수", relation_tag="직장", hierarchy="동")
    db_session.add(person)
    db_session.flush()
    db_session.add(
        PersonAlias(
            person_id=person.id,
            alias="팀장",
            source=ALIAS_SOURCES[0],
            embedding=fake_embedder(["팀장"])[0],
        )
    )
    for i in range(events):
        db_session.add(
            Event(
                person_id=person.id,
                type="meal",
                content=f"식사{i}",
                raw_utterance="원문",
                occurred_at=NOW - timedelta(days=i + 1),
            )
        )
    db_session.flush()
    return person


@pytest.fixture()
def fake_openai(monkeypatch):
    with fake_openai_env(monkeypatch) as server:
        yield server


@pytest.fixture(params=["primary", "fallback"])
def answered(request, fake_openai, monkeypatch):
    if request.param == "primary":
        return _assert_answered_without_fallback
    monkeypatch.setenv("LLM_FALLBACK_MODEL", FALLBACK_MODEL)
    fake_openai.failures[OPENAI_DEFAULT_MODEL] = Failure(503)
    return _assert_answered_by_fallback


@pytest.fixture()
def app_and_client(db_session, fake_embedder):
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_embedder] = lambda: fake_embedder
    return app, logged_in_client(app, db_session)


def test_record_turn_stores_which_model_proposed(answered, app_and_client, db_session):
    app, client = app_and_client
    app.dependency_overrides[get_judge] = lambda: FakeJudge(table={})

    resp = client.post("/chat", json={"utterance": "오늘 날씨 좋다"})

    assert resp.status_code == 200
    assert _LOOP_ERROR_REPLY not in resp.text
    answered(_rows(db_session, "loop_extract", CHAT_SESSION)[0].output["llm"])


def test_query_turn_stores_which_model_answered(answered, app_and_client, db_session, fake_embedder):
    app, client = app_and_client
    person = _seed_person(db_session, fake_embedder, events=3)
    db_session.add(PersonFact(person_id=person.id, key="hobby", value="등산", confidence=0.9))
    db_session.flush()
    utterance = "팀장님 어떤 분이었지?"
    app.dependency_overrides[get_proposer] = lambda: FakeProposer(
        table={utterance: [{"name": "search_person", "args": {"query": "팀장"}}]},
        intents={utterance: "query"},
    )
    app.dependency_overrides[get_judge] = lambda: FakeJudge(table={person.id: 0.95})

    resp = client.post("/chat", json={"utterance": utterance})

    assert resp.status_code == 200
    out = _rows(db_session, "loop_query", CHAT_SESSION)[0].output
    assert out["answer_source"] == "llm"
    answered(out["llm"])


def test_promotion_stores_which_model_extracted(answered, db_session, fake_embedder):
    person = _seed_person(db_session, fake_embedder, events=5)
    ctx = make_ctx(db_session, session_id="paths-promote", now=lambda: NOW)

    after_record(ctx, [person.id], None)

    llm = _rows(db_session, "memory_promote", "paths-promote")[0].output["llm"]
    assert llm["provider"] == "openai"
    answered(llm)


def test_briefing_stores_which_model_composed(answered, db_session, fake_embedder):
    person = _seed_person(db_session, fake_embedder, user_id="paths-brief-user", events=2)
    db_session.add(Schedule(person_id=person.id, title="저녁 약속", scheduled_at=NOW + timedelta(hours=3)))
    db_session.flush()
    ctx = make_ctx(db_session, "paths-brief-user", session_id="paths-brief", now=lambda: NOW)

    run_briefings(ctx, composer=composer_from_env(), trigger="manual")

    rows = [
        row
        for row in _rows(db_session, STEP_BRIEFING_COMPOSE)
        if row.tool_name == BRIEFING_TRACE_TOOL_NAME and row.output["person_id"] == person.id
    ]
    assert rows[0].output["composer"] == "llm"
    assert rows[0].output["llm"]["provider"] == "openai"
    answered(rows[0].output["llm"])


def test_promotion_failure_row_names_both_reasons(fake_openai, monkeypatch, db_session, fake_embedder):
    monkeypatch.setenv("LLM_FALLBACK_MODEL", FALLBACK_MODEL)
    fake_openai.failures[OPENAI_DEFAULT_MODEL] = Failure(503)
    fake_openai.failures[FALLBACK_MODEL] = Failure(503)
    person = _seed_person(db_session, fake_embedder, events=5)
    ctx = make_ctx(db_session, session_id="paths-promote-fail", now=lambda: NOW)

    after_record(ctx, [person.id], None)

    output = _rows(db_session, STEP_MEMORY_ERROR, "paths-promote-fail")[0].output
    assert output["error"] == "JudgeUnavailable"
    assert re.fullmatch(r"api_error\+fallback:api_error@\d+ms", output["message"])
