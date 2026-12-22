from __future__ import annotations

from app.er.types import JudgeUnavailable

TRANSIENT_RATE_LIMIT_CODES = frozenset({"rate_limit_exceeded", "slow_down"})


def should_fall_back(exc: JudgeUnavailable) -> bool:
    import openai

    cause = exc.__cause__
    if isinstance(cause, openai.APIConnectionError):
        return True
    if isinstance(cause, openai.RateLimitError):
        return cause.code in TRANSIENT_RATE_LIMIT_CODES
    return isinstance(cause, openai.APIStatusError) and cause.status_code >= 500
