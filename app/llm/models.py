from __future__ import annotations

import re
from typing import Any

MODEL_PARAMS: dict[str, dict[str, Any]] = {
    "gpt-6-luna": {"reasoning_effort": "none"},
    "gpt-5.6-luna": {"reasoning_effort": "none"},
    "gpt-4o-mini": {},
}

_DATED_NAME = re.compile(r"(.+)-[0-9]{4}-[0-9]{2}-[0-9]{2}")


def base_model_name(model: str) -> str:
    dated = _DATED_NAME.fullmatch(model)
    return dated.group(1) if dated else model


def model_params(model: str) -> dict[str, Any]:
    return MODEL_PARAMS.get(base_model_name(model), {})
