from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request

from app.settings import LIMITS


class ServerBusy(Exception):
    pass


class Lanes:
    def __init__(self) -> None:
        self.requests = asyncio.Semaphore(LIMITS.request_slots)
        self.health = asyncio.Semaphore(1)


def add_lanes(app: FastAPI) -> None:
    app.state.lanes = Lanes()


async def admit(request: Request) -> AsyncIterator[None]:
    lanes: Lanes = request.app.state.lanes
    lane = lanes.health if request.url.path == "/health" else lanes.requests
    try:
        async with asyncio.timeout(LIMITS.admission_wait_seconds):
            await lane.acquire()
    except TimeoutError as exc:
        raise ServerBusy from exc
    try:
        yield
    finally:
        lane.release()
