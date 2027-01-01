from __future__ import annotations

import os
import re
import subprocess

import pytest

from app.jobs.store import LEASE_SECONDS
from app.settings import LIMITS
from tests.test_deploy_files import COMPOSE, ENTRYPOINT, ROOT, _read, _service_blocks


@pytest.fixture
def start_container(tmp_path):
    fake_python = tmp_path / "python"
    fake_python.write_text('#!/bin/sh\necho "$@" >> "$CALLS"\nexit "${PYTHON_EXIT:-0}"\n', encoding="utf-8")
    fake_python.chmod(0o755)
    calls = tmp_path / "calls"
    calls.touch()

    def _start(*command, python_exit="0"):
        env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "CALLS": str(calls), "PYTHON_EXIT": python_exit}
        code = subprocess.run(["sh", str(ROOT / ENTRYPOINT), *command], env=env, timeout=10).returncode
        return code, calls.read_text(encoding="utf-8").splitlines()

    return _start


@pytest.mark.posix_shell
def test_the_image_runs_only_the_command_it_is_given(start_container):
    assert start_container("python", "-m", "app.worker") == (0, ["-m app.worker"])


@pytest.mark.posix_shell
def test_the_image_migrates_and_serves_when_given_no_command(start_container):
    code, calls = start_container()
    assert code == 0
    assert calls[0] == "-m alembic upgrade head"
    assert calls[1].startswith("-m uvicorn app.main:app ")
    assert len(calls) == 2


@pytest.mark.posix_shell
def test_the_server_does_not_start_when_the_migration_fails(start_container):
    assert start_container(python_exit="3") == (3, ["-m alembic upgrade head"])


def _setting(block, name):
    found = re.search(rf"^    {name}:(.*(?:\n {{6}}.*)*)", block, re.M)
    return found and found.group(1).strip()


def test_compose_runs_the_worker_from_the_same_image_after_the_backend_is_healthy():
    services = _service_blocks(_read(COMPOSE))
    worker, backend = services["worker"], services["backend"]

    assert _setting(worker, "command") == '["python", "-m", "app.worker"]'
    for name in ("build", "image", "env_file"):
        assert _setting(worker, name) == _setting(backend, name)
    for name in ("DATABASE_URL", "POSTGRES_PASSWORD"):
        line = re.search(rf"^ +{name}: .+$", backend, re.M)
        assert line and line.group(0) in worker
    assert re.search(r"depends_on:\n +backend:\n +condition: service_healthy", worker)
    assert _setting(worker, "ports") is None


def test_compose_gives_the_worker_time_to_finish_an_ai_call():
    grace = _setting(_service_blocks(_read(COMPOSE))["worker"], "stop_grace_period")
    assert int(grace.removesuffix("s")) >= LEASE_SECONDS


def test_compose_gives_the_backend_time_to_answer_open_requests_and_then_finish_running_turns():
    grace = _setting(_service_blocks(_read(COMPOSE))["backend"], "stop_grace_period")
    answering = re.search(r"--timeout-graceful-shutdown (\d+)", _read(ENTRYPOINT))
    assert answering and grace
    assert LIMITS.turn_answer_wait_seconds < int(answering.group(1))
    assert int(answering.group(1)) + LIMITS.turn_shutdown_seconds < int(grace.removesuffix("s"))
