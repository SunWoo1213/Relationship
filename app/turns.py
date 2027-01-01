from __future__ import annotations

import asyncio
import contextvars
import logging
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager, suppress
from typing import TypeVar

from fastapi import FastAPI
from psycopg.errors import LockNotAvailable
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.admission import slot
from app.observability import job_scope
from app.outside import Answers, Sessions, replay
from app.settings import LIMITS

T = TypeVar("T")

logger = logging.getLogger(__name__)


class TurnPool:
    def __init__(self) -> None:
        self._quick_slots = asyncio.Semaphore(LIMITS.turn_quick_threads)
        self._quick_threads = ThreadPoolExecutor(LIMITS.turn_quick_threads, "quick")
        self._threads = ThreadPoolExecutor(LIMITS.turn_threads, "turn")
        self._seats = threading.Semaphore(LIMITS.turn_connections)
        self._running: set[Future[None]] = set()
        self._closing = False

    def _seated(self, sessions: Sessions) -> Sessions:
        @contextmanager
        def seated() -> Iterator[Session]:
            with self._seats, sessions() as session:
                yield session

        return seated

    async def run(self, sessions: Sessions, work: Callable[[Sessions], T]) -> T:
        context = contextvars.copy_context()
        async with slot(self._quick_slots):
            return await asyncio.wrap_future(self._quick_threads.submit(context.run, work, self._seated(sessions)))

    def start(self, sessions: Sessions, run_next: Callable[[Sessions], bool]) -> Future[None]:
        def run_one() -> None:
            try:
                if not self._closing and run_next(self._seated(sessions)):
                    with job_scope():
                        self.start(sessions, run_next)
            except Exception:
                logger.exception("turn_crashed")

        running = self._threads.submit(contextvars.copy_context().run, run_one)
        self._running.add(running)
        running.add_done_callback(self._running.discard)
        return running

    async def wait_for_running_turns(self) -> bool:
        self._closing = True
        with suppress(TimeoutError):
            async with asyncio.timeout(LIMITS.turn_shutdown_seconds):
                while self._running:
                    await asyncio.wait([asyncio.wrap_future(future) for future in list(self._running)])
        return not self._running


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
