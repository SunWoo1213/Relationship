from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

import app.worker as worker
from app.jobs import work
from tests.fake_openai_server import fake_openai_env
from tests.job_helpers import JobTitleExtractor, add_events, create_account, create_person, delete_account, rows

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def people(db_engine):
    rows("DELETE FROM jobs")
    rows("DELETE FROM worker_heartbeat")
    user_id = f"worker-{uuid.uuid4().hex[:12]}"
    create_account(user_id)
    made = [create_person(user_id) for _ in range(3)]
    for person_id in made:
        add_events(person_id, 5)
    yield made
    delete_account(user_id)


def wait_until(ready, seconds=15):
    deadline = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def statuses():
    return [status for (status,) in rows("SELECT status FROM jobs ORDER BY id")]


def test_the_loop_finishes_waiting_jobs_and_stops_when_told(people, monkeypatch):
    monkeypatch.setattr(work, "extractor_from_env", lambda: JobTitleExtractor())
    stop = threading.Event()
    thread = threading.Thread(target=worker.loop, args=(stop,))
    thread.start()
    try:
        wait_until(lambda: statuses() == ["done"] * 3)
    finally:
        stop.set()
        thread.join(timeout=10)
    assert not thread.is_alive()


def test_a_worker_with_no_free_hands_still_says_it_is_alive(people, monkeypatch):
    monkeypatch.setattr(worker, "THREADS", 1)
    monkeypatch.setattr(worker, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(worker, "UPKEEP_SECONDS", 0.05)
    answering, answer = threading.Event(), threading.Event()

    def slow():
        answering.set()
        answer.wait(15)

    monkeypatch.setattr(work, "extractor_from_env", lambda: JobTitleExtractor(slow))
    stop = threading.Event()
    thread = threading.Thread(target=worker.loop, args=(stop,))
    thread.start()
    try:
        assert answering.wait(10)
        first = rows("SELECT seen_at FROM worker_heartbeat")
        wait_until(lambda: rows("SELECT seen_at FROM worker_heartbeat") > first)
        assert statuses().count("running") == 1
    finally:
        answer.set()
        stop.set()
        thread.join(timeout=10)


def start_worker(**env):
    return subprocess.Popen(
        [sys.executable, "-m", "app.worker"],
        cwd=REPO_ROOT,
        env={**os.environ, **env},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )


def test_sigterm_during_an_ai_call_finishes_that_job_and_takes_no_other(people, monkeypatch):
    with fake_openai_env(monkeypatch) as server:
        server.delay_ms = 1000
        rows("UPDATE jobs SET run_at = now() + interval '1 hour' WHERE id > (SELECT min(id) FROM jobs)")
        process = start_worker()
        wait_until(lambda: server.requests)
        process.send_signal(signal.SIGTERM)
        rows("UPDATE jobs SET run_at = now() WHERE status = 'queued'")
        out, err = process.communicate(timeout=20)

    assert (process.returncode, err) == (0, "")
    assert statuses() == ["done", "queued", "queued"]
    lines = [json.loads(line) for line in out.splitlines()]
    assert [line["message"] for line in lines] == ["worker_started", "ai_call", "job_finished", "worker_stopped"]


def test_a_worker_without_a_database_exits_with_an_error_line():
    process = start_worker(POSTGRES_HOST="127.0.0.1", POSTGRES_PORT="1", DATABASE_URL="")
    out, err = process.communicate(timeout=30)

    assert (process.returncode, err) == (1, "")
    last = json.loads(out.splitlines()[-1])
    assert (last["level"], last["message"]) == ("ERROR", "worker_crashed")
    assert last["error"][0]["type"] == "sqlalchemy.exc.OperationalError"
