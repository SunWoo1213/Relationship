from __future__ import annotations

import asyncio
import threading
import time
from contextlib import contextmanager

import pytest

from app import turns
from app.admission import ServerBusy
from app.settings import LIMITS
from app.turns import TurnPool


def test_turns_and_quick_work_together_never_use_more_database_connections_than_their_share():
    open_now, most = 0, 0
    counting = threading.Lock()

    @contextmanager
    def sessions():
        nonlocal open_now, most
        with counting:
            open_now += 1
            most = max(most, open_now)
        yield
        with counting:
            open_now -= 1

    def work(seated):
        with seated():
            time.sleep(0.02)

    async def crowd():
        pool = TurnPool()
        long_work = [asyncio.wrap_future(pool.start(sessions, work)) for _ in range(LIMITS.turn_connections * 5)]
        await asyncio.gather(*long_work, *(pool.run(sessions, work) for _ in range(LIMITS.turn_connections * 5)))

    asyncio.run(crowd())

    assert most == LIMITS.turn_connections


def test_a_request_that_finds_every_quick_thread_taken_is_told_the_server_is_busy(monkeypatch):
    monkeypatch.setattr(turns, "LIMITS", LIMITS._replace(turn_quick_threads=1))
    monkeypatch.setattr("app.admission.LIMITS", LIMITS._replace(admission_wait_seconds=0.1))
    release = threading.Event()

    async def crowd():
        pool = TurnPool()
        first = asyncio.create_task(pool.run(None, lambda seated: release.wait(10)))
        await asyncio.sleep(0)
        try:
            with pytest.raises(ServerBusy):
                await pool.run(None, lambda seated: None)
        finally:
            release.set()
        assert await first
        await pool.run(None, lambda seated: None)

    asyncio.run(crowd())


def test_waiting_for_running_turns_ends_when_they_end_or_when_time_is_up(monkeypatch):
    monkeypatch.setattr(turns, "LIMITS", LIMITS._replace(turn_shutdown_seconds=0.3))
    quick, stuck = threading.Event(), threading.Event()

    async def stop():
        pool = TurnPool()
        sent = [pool.start(None, lambda seated, end=end: not end.wait(10)) for end in (quick, stuck)]
        started = time.monotonic()
        quick.set()
        in_time = await pool.wait_for_running_turns()
        waited = time.monotonic() - started
        stuck.set()
        await asyncio.gather(*map(asyncio.wrap_future, sent))
        return in_time, waited, await pool.wait_for_running_turns()

    in_time, waited, nothing_left = asyncio.run(stop())

    assert (in_time, nothing_left) == (False, True)
    assert 0.3 <= waited < 2
