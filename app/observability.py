from __future__ import annotations

import json
import logging
import time
import traceback
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"
APP_DIR = Path(__file__).resolve().parent

access_log = logging.getLogger("app.access")


@dataclass
class RequestInfo:
    request_id: str
    user_id: str | None = None


_current: ContextVar[RequestInfo | None] = ContextVar("request_info", default=None)


def note_user(user_id: str) -> None:
    info = _current.get()
    if info is not None:
        info.user_id = user_id


def response_headers() -> dict[str, str]:
    headers = {"Cache-Control": "no-store"}
    info = _current.get()
    if info is not None:
        headers[REQUEST_ID_HEADER] = info.request_id
    return headers


@contextmanager
def job_scope(name: str | None = None) -> Iterator[None]:
    token = _current.set(RequestInfo(f"job-{name or uuid.uuid4().hex}"))
    try:
        yield
    finally:
        _current.reset(token)


def log_step_failed(
    logger: logging.Logger, step: str, error: Exception, code: str | None = None
) -> None:
    fields = {"step": step, "error_type": type(error).__name__, "code": code}
    logger.warning("step_failed", extra={"fields": fields})


class RequestLogMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        _current.set(RequestInfo(uuid.uuid4().hex))
        started = time.monotonic()
        status = 500

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                for name, value in response_headers().items():
                    headers.setdefault(name, value)
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            fields = {
                "method": scope["method"],
                "route": getattr(scope.get("route"), "path", None),
                "status": status,
                "ms": round((time.monotonic() - started) * 1000),
            }
            access_log.info("request", extra={"fields": fields})


def _place(frame: traceback.FrameSummary) -> str:
    return f"{'/'.join(Path(frame.filename).parts[-2:])}:{frame.lineno} {frame.name}"


def describe_error(exc: BaseException | None) -> list[dict[str, object]]:
    causes: list[dict[str, object]] = []
    while exc is not None:
        frames = traceback.extract_tb(exc.__traceback__)
        shown = [f for f in frames[:-1] if Path(f.filename).is_relative_to(APP_DIR)] + frames[-1:]
        causes.append(
            {
                "type": f"{type(exc).__module__}.{type(exc).__qualname__}",
                "at": [_place(frame) for frame in shown],
            }
        )
        if exc.__cause__ is not None or exc.__suppress_context__:
            exc = exc.__cause__
        else:
            exc = exc.__context__
    return causes


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        info = _current.get()
        line = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": info.request_id if info else None,
            "user_id": info.user_id if info else None,
            "message": record.getMessage().strip(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            line["error"] = describe_error(record.exc_info[1])
        return json.dumps(line, ensure_ascii=False)
