from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

import app.db.session as db_session_module
from app.auth.deps import current_user
from app.auth.passwords import hash_password
from app.db.models import User
from app.db.session import get_session
from app.main import create_app

PW = "test-only-pass-1234"
INTERNAL_ERROR = {"detail": {"code": "internal_error"}}


@pytest.fixture()
def fake_db(monkeypatch):
    session = MagicMock()
    session.begin_nested.return_value.__exit__.return_value = False
    monkeypatch.setattr(db_session_module, "SessionLocal", lambda: session)
    return session


def _logged_in_app():
    app = create_app()
    app.dependency_overrides[current_user] = lambda: User(id="u1", username="u1", nickname="n1")
    return app


def _client(app) -> TestClient:
    return TestClient(
        app,
        raise_server_exceptions=False,
        base_url="https://testserver",
        headers={"Origin": "https://testserver"},
    )


def _assert_failed_without_cookie(resp) -> None:
    assert resp.status_code == 500
    assert resp.json() == INTERNAL_ERROR
    assert "set-cookie" not in resp.headers


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/auth/privacy-notice"), ("POST", "/auth/logout"), ("DELETE", "/auth/mcp-token")],
)
def test_failed_commit_is_answered_with_500(fake_db, method, path):
    fake_db.commit.side_effect = RuntimeError("commit failed")
    _assert_failed_without_cookie(_client(_logged_in_app()).request(method, path))
    fake_db.rollback.assert_called_once()


def test_signup_with_failed_commit_gives_no_account_and_no_cookie(fake_db):
    fake_db.execute.return_value.first.return_value = None
    fake_db.commit.side_effect = RuntimeError("commit failed")
    resp = _client(create_app()).post(
        "/auth/signup",
        json={
            "username": "alice",
            "password": PW,
            "nickname": "앨리스",
            "privacy_notice_accepted": True,
        },
    )
    _assert_failed_without_cookie(resp)
    fake_db.rollback.assert_called_once()


def test_login_with_failed_commit_gives_no_cookie(fake_db):
    fake_db.execute.return_value.scalar_one_or_none.return_value = User(
        id="u1", username="alice", nickname="앨리스", password_hash=hash_password(PW)
    )
    fake_db.commit.side_effect = RuntimeError("commit failed")
    resp = _client(create_app()).post("/auth/login", json={"username": "alice", "password": PW})
    _assert_failed_without_cookie(resp)
    fake_db.rollback.assert_called_once()


def test_reply_starts_after_commit(fake_db):
    seen: list[str] = []
    fake_db.commit.side_effect = lambda: seen.append("commit")
    app = _logged_in_app()

    async def recording(scope, receive, send):
        async def record(message):
            seen.append(message["type"])
            await send(message)

        await app(scope, receive, record)

    resp = _client(recording).post("/auth/privacy-notice")
    assert resp.status_code == 204
    assert seen.index("commit") < seen.index("http.response.start")


def test_every_route_closes_its_session_before_replying():
    def walk(dependant):
        for sub in dependant.dependencies:
            yield sub
            yield from walk(sub)

    scopes = {
        (route.path, sub.scope)
        for route in create_app().routes
        if isinstance(route, APIRoute)
        for sub in walk(route.dependant)
        if sub.call is get_session
    }
    assert scopes
    assert {scope for _path, scope in scopes} == {"function"}
