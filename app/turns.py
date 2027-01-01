from __future__ import annotations

import asyncio
import contextvars
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import TypeVar

from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.admission import slot
from app.outside import Sessions
from app.settings import LIMITS

T = TypeVar("T")


class TurnPool:
    def __init__(self) -> None:
        self._slots = asyncio.Semaphore(LIMITS.turn_threads)
        self._threads = ThreadPoolExecutor(LIMITS.turn_threads, "turn")
        self._seats = threading.Semaphore(LIMITS.turn_connections)

    async def run(self, sessions: Sessions, work: Callable[[Sessions], T]) -> T:
        @contextmanager
        def seated() -> Iterator[Session]:
            with self._seats, sessions() as session:
                yield session

        async with slot(self._slots):
            context = contextvars.copy_context()
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(self._threads, lambda: context.run(work, seated))


def add_turns(app: FastAPI) -> None:
    app.state.turns = TurnPool()
