from __future__ import annotations

import uuid
from typing import Any

import httpx


def send(client: httpx.Client, utterance: str, key: object = None, headers: dict[str, str] | None = None) -> Any:
    sent = {"Idempotency-Key": str(key or uuid.uuid4()), **(headers or {})}
    return client.post("/chat", json={"utterance": utterance}, headers=sent)
