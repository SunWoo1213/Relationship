from __future__ import annotations

import time
from dataclasses import dataclass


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
