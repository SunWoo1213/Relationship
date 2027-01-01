from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar

from app.er.types import JudgeUnavailable

logger = logging.getLogger(__name__)

T = TypeVar("T")


def milliseconds_since(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def reason(error: Exception) -> dict[str, str | None]:
    code = str(error) if isinstance(error, JudgeUnavailable) else None
    return {"error_type": type(error).__name__, "code": code}


def log_ai_call(step: str, call: Callable[[], T]) -> T:
    started = time.monotonic()
    outcome: dict[str, object] = {}
    try:
        result = call()
        outcome = {name: getattr(result, name) for name in ("tokens_in", "tokens_out") if hasattr(result, name)}
        return result
    except Exception as error:
        outcome = {**reason(error)}
        raise
    finally:
        logger.info("ai_call", extra={"fields": {"step": step, "ms": milliseconds_since(started), **outcome}})
