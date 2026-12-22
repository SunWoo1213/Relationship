from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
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


class FakeOpenAIServer:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                server.requests.append(body)
                tool_name = body["tool_choice"]["function"]["name"]
                payload = json.dumps(_completion(body["model"], tool_name)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._httpd.server_address[1]}/v1"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self) -> FakeOpenAIServer:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join()


def _completion(requested_model: str, tool_name: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "created": 0,
        "model": answering_model(requested_model),
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": tool_name, "arguments": json.dumps(TOOL_ARGS[tool_name])},
                        }
                    ],
                },
            }
        ],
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
        yield server
