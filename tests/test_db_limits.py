from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

import app.db.session as session_module
from app.api.deps import get_session
from app.main import create_app
from app.settings import ER_JUDGE_MAX_RETRIES, ER_JUDGE_TIMEOUT, LIMITS

LOCK_KEY = 760_000_001


@pytest.fixture
def short_limits_engine(db_engine: Engine, monkeypatch) -> Iterator[Engine]:
    limits = LIMITS._replace(db_statement_timeout_ms=600, db_lock_timeout_ms=200)
    monkeypatch.setattr(session_module, "LIMITS", limits)
    monkeypatch.setattr(session_module, "_engine", None)
    engine = session_module.get_engine()
    yield engine
    engine.dispose()


@pytest.fixture
def sql_client(short_limits_engine: Engine) -> TestClient:
    app = create_app()

    @app.get("/_sql")
    def _sql(statement: str, session: Session = Depends(get_session, scope="function")) -> None:
        session.execute(text(statement))

    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def held_lock(db_engine: Engine) -> Iterator[None]:
    with db_engine.connect() as holder:
        holder.execute(text(f"SELECT pg_advisory_xact_lock({LOCK_KEY})"))
        yield


def test_every_connection_carries_the_limits(db_engine):
    names = ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout")

    with db_engine.connect() as conn:
        shown = {name: conn.execute(text(f"SHOW {name}")).scalar_one() for name in names}

    assert shown == {
        "statement_timeout": "1min",
        "lock_timeout": "45s",
        "idle_in_transaction_session_timeout": "0",
    }


def test_the_lock_limit_outlasts_the_ai_call_a_briefing_makes_while_holding_a_row():
    longest_ai_wait_ms = ER_JUDGE_TIMEOUT * (1 + ER_JUDGE_MAX_RETRIES) * 1000

    assert longest_ai_wait_ms < LIMITS.db_lock_timeout_ms < LIMITS.db_statement_timeout_ms


def test_a_database_error_does_not_quote_the_values(db_session):
    with pytest.raises(DataError) as caught:
        db_session.execute(text("SELECT CAST(:a AS int)"), {"a": "민수가 이혼했대"})

    assert "[parameters:" not in str(caught.value)


@pytest.mark.parametrize(
    ("statement", "reason"),
    [
        (f"SELECT pg_advisory_xact_lock({LOCK_KEY})", "LockNotAvailable"),
        ("SELECT pg_sleep(3)", "QueryCanceled"),
    ],
)
def test_a_database_wait_that_hits_the_limit_is_answered_busy(sql_client, held_lock, caplog, statement, reason):
    with caplog.at_level(logging.WARNING, logger="app"):
        resp = sql_client.get("/_sql", params={"statement": statement})

    assert resp.status_code == 503
    assert resp.json() == {"detail": {"code": "busy"}}
    assert int(resp.headers["Retry-After"]) > 0
    records = [r for r in caplog.records if r.message == "server_busy"]
    assert [(r.levelname, r.fields) for r in records] == [("WARNING", {"reason": reason})]


def test_other_database_errors_are_still_a_500(sql_client):
    resp = sql_client.get("/_sql", params={"statement": "SELECT 1/0"})

    assert resp.status_code == 500
    assert resp.json() == {"detail": {"code": "internal_error"}}
