from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from app.agent.propose import PROPOSAL_TOOL_NAME
from app.agent.respond import QUERY_ANSWER_TOOL_NAME
from app.briefing.compose import BRIEFING_TOOL_NAME
from app.memory.extract import FACTS_TOOL_NAME

FAKE_KEY = "FAKE-TEST-ONLY-NOT-A-REAL-KEY-4f21"
ANSWER_TEXT = "민수 팀장님과 최근에 식사를 했어요."
ANSWER_DATE_SUFFIX = "-2027-01-01"

TOOL_ARGS: dict[str, dict[str, Any]] = {
    PROPOSAL_TOOL_NAME: {"tool_calls": []},
    FACTS_TOOL_NAME: {"facts": []},
    QUERY_ANSWER_TOOL_NAME: {"answer": ANSWER_TEXT},
    BRIEFING_TOOL_NAME: {"pattern_sentences": [], "lines": [], "suggestion": None},
}

MODEL_ENV_NAMES = (
    "OPENAI_MODEL",
    "LLM_MODEL_PROPOSE",
    "LLM_MODEL_EXTRACT",
    "LLM_MODEL_RESPOND",
    "LLM_MODEL_COMPOSE",
    "LLM_MODEL_JUDGE",
    "LLM_PROVIDERS_ENABLED",
    "LLM_FALLBACK_MODEL",
    "LLM_FALLBACK_MODEL_PROPOSE",
    "LLM_FALLBACK_MODEL_EXTRACT",
    "LLM_FALLBACK_MODEL_RESPOND",
    "LLM_FALLBACK_MODEL_COMPOSE",
)


def answering_model(requested: str) -> str:
    return requested + ANSWER_DATE_SUFFIX


@dataclass(frozen=True)
class Failure:
    status: int
    code: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


SCHEMA_FAILURE = Failure(200)


class FakeOpenAIServer:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.failures: dict[str, Failure] = {}
        self.delay_ms = 0
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                server.requests.append(body)
                time.sleep(server.delay_ms / 1000)
                failure = server.failures.get(body["model"])
                if failure is None:
                    self._reply(200, _completion(body["model"], body["tool_choice"]["function"]["name"]), {})
                elif failure == SCHEMA_FAILURE:
                    self._reply(200, _completion(body["model"], None), {})
                else:
                    error = {"error": {"message": "m", "type": failure.code, "code": failure.code}}
                    self._reply(failure.status, error, {"retry-after-ms": "1", **failure.headers})

            def _reply(self, status: int, body: dict[str, Any], headers: dict[str, str]) -> None:
                payload = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._httpd.server_address[1]}/v1"
        self._thread = threading.Thread(target=self._httpd.serve_forever, args=(0.01,), daemon=True)

    def __enter__(self) -> FakeOpenAIServer:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join()


def _completion(requested_model: str, tool_name: str | None) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": None}
    if tool_name is not None:
        message["tool_calls"] = [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": tool_name, "arguments": json.dumps(TOOL_ARGS[tool_name])},
            }
        ]
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "created": 0,
        "model": answering_model(requested_model),
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


@contextmanager
def fake_openai_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOpenAIServer]:
    for name in MODEL_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    with FakeOpenAIServer() as server:
        monkeypatch.setenv("OPENAI_BASE_URL", server.base_url)
        monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        yield server
