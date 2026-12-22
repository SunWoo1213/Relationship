from __future__ import annotations

from typing import Any

MODEL_PARAMS: dict[str, dict[str, Any]] = {
    "gpt-6-luna": {"reasoning_effort": "none"},
    "gpt-4o-mini": {},
}


def model_params(model: str) -> dict[str, Any]:
    return MODEL_PARAMS.get(model, {})
