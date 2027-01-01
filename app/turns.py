from __future__ import annotations

import asyncio
import contextvars
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any, TypeVar
from weakref import WeakValueDictionary

from fastapi import FastAPI
from psycopg.errors import LockNotAvailable
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.admission import slot
from app.outside import Answers, Sessions, replay
from app.settings import LIMITS

T = TypeVar("T")


class TurnPool:
    def __init__(self) -> None:
        self._slots = asyncio.Semaphore(LIMITS.turn_threads)
        self._threads = ThreadPoolExecutor(LIMITS.turn_threads, "turn")
        self._seats = threading.Semaphore(LIMITS.turn_connections)
        self._running: set[Future[Any]] = set()
        self._accounts: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def account(self, user_id: str) -> asyncio.Lock:
        return self._accounts.setdefault(user_id, asyncio.Lock())

    async def run(self, sessions: Sessions, work: Callable[[Sessions], T]) -> T:
        async with slot(self._slots):
            return await self._run(sessions, work)

    async def run_accepted(self, sessions: Sessions, work: Callable[[Sessions], T]) -> T:
        async with self._slots:
            return await self._run(sessions, work)

    async def _run(self, sessions: Sessions, work: Callable[[Sessions], T]) -> T:
        @contextmanager
        def seated() -> Iterator[Session]:
            with self._seats, sessions() as session:
                yield session

        context = contextvars.copy_context()
        running = self._threads.submit(context.run, work, seated)
        self._running.add(running)
        running.add_done_callback(self._running.discard)
        return await asyncio.wrap_future(running)

    async def wait_for_running_turns(self) -> bool:
        running = [asyncio.wrap_future(future) for future in list(self._running)]
        if not running:
            return True
        _, unfinished = await asyncio.wait(running, timeout=LIMITS.turn_shutdown_seconds)
        return not unfinished


def replay_turn(
    seated: Sessions,
    body: Callable[[Session, Answers], T],
    before_ask: Callable[[Session], None] = lambda _session: None,
) -> T:
    def body_with_short_lock_waits(session: Session, answers: Answers) -> T:
        session.execute(
            text("SELECT set_config('lock_timeout', :wait, true)"), {"wait": str(LIMITS.turn_lock_wait_ms)}
        )
        return body(session, answers)

    answers = Answers()
    waited, pause = 0, LIMITS.turn_lock_wait_ms
    while True:
        try:
            return replay(seated, body_with_short_lock_waits, before_ask, answers)
        except OperationalError as error:
            if not isinstance(error.orig, LockNotAvailable) or waited >= LIMITS.db_lock_timeout_ms:
                raise
        time.sleep(pause / 1000)
        waited += LIMITS.turn_lock_wait_ms + pause
        pause = min(2 * pause, LIMITS.turn_retry_pause_ms)


def add_turns(app: FastAPI) -> None:
    app.state.turns = TurnPool()
