from __future__ import annotations

import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

import app.db.session as session_module
from app.api.deps import get_session
from app.main import create_app
from app.settings import LIMITS
from tests.live_server import serve

pytestmark = pytest.mark.usefixtures("db_engine")


class Holding:
    def __init__(self, app: FastAPI | None = None) -> None:
        self.release = threading.Event()
        self.inside = threading.Semaphore(0)
        self.app = app or create_app()
        self.app.add_api_route("/_hold", self._hold, methods=["GET"])

    def _hold(self, session: Session = Depends(get_session, scope="function")) -> None:
        session.execute(text("SELECT 1"))
        self.inside.release()
        self.release.wait(30)

    def wait_until_inside(self, count: int) -> None:
        for _ in range(count):
            assert self.inside.acquire(timeout=10)


def test_a_crowd_behind_slow_requests_is_answered_quickly_once_they_finish():
    holding = Holding()
    slow, crowd = 15, 80

    with serve(holding.app) as http, ThreadPoolExecutor(slow + crowd) as pool:
        try:
            held = [pool.submit(http.get, "/_hold") for _ in range(slow)]
            holding.wait_until_inside(slow)
            waiting = [
                pool.submit(http.get, f"/auth/availability?username=nobody{n}") for n in range(crowd)
            ]
            time.sleep(1)
        finally:
            released = time.monotonic()
            holding.release.set()
        statuses = Counter(f.result().status_code for f in (*held, *waiting))
        elapsed = time.monotonic() - released

    assert statuses == {200: slow + crowd}
    assert elapsed < 10


def test_health_answers_while_every_request_slot_is_taken():
    holding = Holding()
    slots = LIMITS.request_slots

    with serve(holding.app) as http, ThreadPoolExecutor(slots + 1) as pool:
        try:
            held = [pool.submit(http.get, "/_hold") for _ in range(slots)]
            holding.wait_until_inside(slots)
            health = http.get("/health", timeout=3)
            waiting = pool.submit(http.get, "/auth/availability?username=nobody")
            time.sleep(0.3)
            waited = not waiting.done()
        finally:
            holding.release.set()
        statuses = [f.result().status_code for f in (*held, waiting)]

    assert health.status_code == 200
    assert waited
    assert statuses == [200] * (slots + 1)


def test_a_request_that_waits_too_long_for_a_slot_is_answered_busy(monkeypatch):
    one_slot = LIMITS._replace(request_slots=1, admission_wait_seconds=0.2)
    monkeypatch.setattr("app.admission.LIMITS", one_slot)
    holding = Holding()

    with serve(holding.app) as http, ThreadPoolExecutor(1) as pool:
        try:
            held = pool.submit(http.get, "/_hold")
            holding.wait_until_inside(1)
            refused = http.get("/auth/availability?username=nobody")
        finally:
            holding.release.set()
        assert held.result().status_code == 200
        after = http.get("/auth/availability?username=nobody")

    assert refused.status_code == 503
    assert refused.json() == {"detail": {"code": "busy"}}
    assert int(refused.headers["Retry-After"]) > 0
    assert after.status_code == 200


def test_the_pool_has_a_connection_for_every_slot_every_turn_and_the_background_work(monkeypatch):
    monkeypatch.setattr(session_module, "_engine", None)
    engine: Engine = session_module.get_engine()
    wanted = LIMITS.request_slots + LIMITS.turn_connections + LIMITS.db_reserved_connections

    try:
        connections = [engine.connect() for _ in range(wanted)]
        opened = len(connections)
        for connection in connections:
            connection.close()
    finally:
        engine.dispose()

    assert opened == wanted
