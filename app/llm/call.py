from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LlmCall:
    requested_model: str
    elapsed_ms: int
    primary_error: str | None = None

    @property
    def fallback_used(self) -> bool:
        return self.primary_error is not None


def elapsed_ms_since(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def llm_trace(model: str | None, call: LlmCall | None) -> dict[str, Any]:
    if call is None:
        return {"model": model}
    return {
        "model": model,
        "requested_model": call.requested_model,
        "fallback_used": call.fallback_used,
        "primary_error": call.primary_error,
        "elapsed_ms": call.elapsed_ms,
    }
