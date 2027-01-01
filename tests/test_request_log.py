from __future__ import annotations

import asyncio
import io
import json
import logging
import logging.config
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_embedder, get_proposer, get_session
from app.api.schemas import ChatOut
from app.briefing.scheduler import run_scheduler_loop
from app.main import create_app
from tests.auth_helpers import DEFAULT_USER_ID, logged_in_client
from tests.chat_client import send
from tests.job_helpers import rows
from tests.live_server import serve

LOG_CONFIG = Path(__file__).resolve().parents[1] / "app" / "log_config.json"
SECRET = "민수가 이혼했대"


@pytest.fixture
def boom_app():
    app = create_app()

    @app.get("/_boom")
    def _boom() -> None:
        logging.getLogger("app.boom").warning("before")
        raise RuntimeError(SECRET)

    return app


@pytest.fixture
def client(boom_app):
    return TestClient(boom_app, raise_server_exceptions=False)


@pytest.fixture
def log_text():
    loggers = [logging.getLogger(n) for n in ("", "app", "uvicorn", "uvicorn.access")]
    before = [(lg, lg.handlers[:], lg.level, lg.propagate) for lg in loggers]
    logging.config.dictConfig(json.loads(LOG_CONFIG.read_text(encoding="utf-8")))
    out = io.StringIO()
    logging.getLogger().handlers[0].setStream(out)
    yield out.getvalue
    for lg, handlers, level, propagate in before:
        lg.handlers[:] = handlers
        lg.setLevel(level)
        lg.propagate = propagate


def _lines(log_text) -> list[dict]:
    return [json.loads(line) for line in log_text().splitlines()]


@pytest.mark.parametrize(
    ("method", "path", "headers", "status"),
    [
        ("GET", "/auth/me", {}, 401),
        ("GET", "/no-such-path", {}, 404),
        ("POST", "/auth/login", {"Origin": "https://evil.example"}, 403),
        ("GET", "/_boom", {}, 500),
    ],
)
def test_every_response_carries_a_request_id(client, method, path, headers, status):
    resp = client.request(method, path, headers=headers)

    assert resp.status_code == status
    assert len(resp.headers["X-Request-ID"]) == 32


def test_request_id_is_new_each_time_and_ignores_the_client_value(client):
    ids = {
        client.get("/auth/me", headers={"X-Request-ID": "evil"}).headers["X-Request-ID"]
        for _ in range(3)
    }

    assert len(ids) == 3
    assert "evil" not in ids


def test_all_lines_of_a_failed_request_share_the_response_id(boom_app, log_text):
    with serve(boom_app) as http:
        resp = http.get("/_boom")

    request_id = resp.headers["X-Request-ID"]
    mine = [line for line in _lines(log_text) if line["request_id"] == request_id]
    by_logger = {line["logger"]: line for line in mine}

    assert set(by_logger) == {"app.boom", "app.access", "uvicorn.error"}
    access = by_logger["app.access"]
    assert (access["method"], access["route"], access["status"]) == ("GET", "/_boom", 500)


def test_an_error_line_names_the_exception_and_place_but_not_its_text(boom_app, log_text):
    with serve(boom_app) as http:
        http.get("/_boom")

    error = next(line for line in _lines(log_text) if line["logger"] == "uvicorn.error" and "error" in line)

    assert error["level"] == "ERROR"
    assert [cause["type"] for cause in error["error"]] == ["builtins.RuntimeError"]
    assert error["error"][0]["at"][-1].startswith("tests/test_request_log.py:")
    assert error["error"][0]["at"][-1].endswith(" _boom")
    assert SECRET not in log_text()


def test_log_lines_do_not_contain_the_query_string(client, log_text):
    client.get("/no-such-path?username=sunny_99")

    assert _lines(log_text)
    assert "sunny_99" not in log_text()


def test_uvicorn_access_log_is_silent(log_text):
    logging.getLogger("uvicorn.error").info("started")
    logging.getLogger("uvicorn.access").info('"GET /auth/availability?username=sunny_99" 200')

    assert [line["message"] for line in _lines(log_text)] == ["started"]


def test_lines_of_one_briefing_loop_round_share_a_job_id(log_text):
    rounds: list[int] = []

    def run_once() -> None:
        rounds.append(1)
        logging.getLogger("app.job").warning("round")
        raise RuntimeError(SECRET)

    async def run() -> None:
        task = asyncio.create_task(run_scheduler_loop(interval_seconds=0.01, run_once=run_once))
        while len(rounds) < 3:
            await asyncio.sleep(0.01)
        task.cancel()

    asyncio.run(run())
    ids = [line["request_id"] for line in _lines(log_text)][:4]

    assert ids[0] == ids[1] != ids[2] == ids[3]
    assert all(request_id.startswith("job-") for request_id in ids)
    assert SECRET not in log_text()


def _pydantic_error() -> None:
    ChatOut.model_validate({"reply": {SECRET: 1}, "session_id": "x"})


def _database_error() -> None:
    rows("SELECT CAST(:a AS int)", a=SECRET)


def _key_error() -> None:
    raise KeyError(SECRET)


@pytest.mark.parametrize(
    ("fail", "error_type"),
    [
        (_pydantic_error, "pydantic_core._pydantic_core.ValidationError"),
        (_database_error, "sqlalchemy.exc.DataError"),
        (_key_error, "builtins.KeyError"),
    ],
)
def test_a_failing_chat_leaves_no_chat_text_or_token_in_the_log(db_session, log_text, fail, error_type):
    class FailingProposer:
        def propose(self, utterance, now):
            fail()

    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_embedder] = lambda: None
    app.dependency_overrides[get_proposer] = FailingProposer
    cookies = logged_in_client(app, db_session).cookies

    with serve(app, cookies) as http:
        resp = send(http, SECRET)

    assert (resp.status_code, resp.json()["turn"]["error"]) == (200, "internal_error")
    lines = _lines(log_text)
    error = next(line for line in lines if "error" in line)
    assert error["request_id"] == resp.headers["X-Request-ID"]
    assert error["error"][0]["type"] == error_type
    access = next(line for line in lines if line["logger"] == "app.access")
    assert (access["route"], access["status"], access["user_id"]) == ("/chat", 200, DEFAULT_USER_ID)
    for private in (SECRET, *cookies.values()):
        assert private not in log_text()
