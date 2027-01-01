from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from app.db.session import SessionLocal
from app.main import create_app
from tests.auth_helpers import committed_login
from tests.chat_client import send
from tests.fake_openai_server import fake_openai_env
from tests.job_helpers import rows
from tests.live_server import cookie_header
from tests.test_worker import REPO_ROOT, wait_until

pytestmark = pytest.mark.dbtest


def start_server(port, graceful_seconds):
    flags = ["--port", str(port), "--timeout-graceful-shutdown", str(graceful_seconds)]
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", *flags],
        cwd=REPO_ROOT,
        env=os.environ,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def free_port():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        return taken.getsockname()[1]


def is_up(client):
    try:
        return client.get("/health").status_code == 200
    except httpx.TransportError:
        return False


def test_a_server_told_to_stop_finishes_the_turn_it_is_running(db_engine, monkeypatch):
    user_id, port = f"stop-{uuid.uuid4().hex[:12]}", free_port()
    with (
        fake_openai_env(monkeypatch) as ai,
        committed_login(create_app(), SessionLocal, user_id) as logged_in,
        httpx.Client(base_url=f"http://127.0.0.1:{port}", headers=cookie_header(logged_in.cookies)) as client,
        ThreadPoolExecutor(1) as pool,
    ):
        server = start_server(port, graceful_seconds=1)
        try:
            wait_until(lambda: is_up(client))
            ai.delay_ms = 3000
            sent = pool.submit(send, client, "안녕")
            wait_until(lambda: ai.requests)
            server.send_signal(signal.SIGTERM)
            stopping = time.monotonic()
            server.wait(20)
            took = time.monotonic() - stopping
            sent.exception(10)
            left = rows("SELECT status, attempt FROM turns WHERE user_id = :u", u=user_id)
        finally:
            server.kill()

    assert left == [("done", 1)]
    assert took < 10
