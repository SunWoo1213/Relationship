from __future__ import annotations

import socket
import threading
from types import SimpleNamespace

import openai

import app.embedding as embedding_module
from app.embedding import OpenAIEmbeddingProvider


def test_embedding_client_has_time_limit_and_one_retry(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "FAKE-TEST-ONLY")

    client = OpenAIEmbeddingProvider()._get_client()

    assert client.timeout == 10.0
    assert client.max_retries == 1


def test_embedding_gives_up_when_server_never_answers(monkeypatch):
    server = socket.create_server(("127.0.0.1", 0))
    opened: list[socket.socket] = []

    def accept() -> None:
        while True:
            try:
                opened.append(server.accept()[0])
            except OSError:
                return

    threading.Thread(target=accept, daemon=True).start()
    monkeypatch.setenv("OPENAI_API_KEY", "FAKE-TEST-ONLY")
    monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{server.getsockname()[1]}/v1")
    monkeypatch.setattr(
        embedding_module,
        "LIMITS",
        SimpleNamespace(embedding_timeout_seconds=0.2, embedding_max_retries=1),
        raising=False,
    )
    result: list[BaseException] = []

    def call() -> None:
        try:
            OpenAIEmbeddingProvider().embed(["민수"])
        except Exception as exc:
            result.append(exc)

    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    worker.join(5)
    server.close()

    assert not worker.is_alive()
    assert isinstance(result[0], openai.APITimeoutError)
    assert len(opened) == 2
