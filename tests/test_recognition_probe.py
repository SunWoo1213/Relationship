from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import httpx
import pytest

from evaluation.recognition import probe


def _llm(model: str | None, requested: str, *, fallback_used: bool = False) -> dict[str, Any]:
    return {
        "model": model,
        "requested_model": requested,
        "fallback_used": fallback_used,
        "primary_error": "timeout" if fallback_used else None,
        "elapsed_ms": 10,
    }


def _rows(extract_llm: dict[str, Any] | None, query_llm: dict[str, Any] | None = None) -> dict[int, dict[str, Any]]:
    extract: dict[str, Any] = {"tool_calls": [], "raw": {"intent": "query"}, "intent": "query"}
    if extract_llm is not None:
        extract["llm"] = extract_llm
    rows: dict[int, dict[str, Any]] = {
        1: {"id": 1, "step": "loop_extract", "session_id": "chat:1", "output": extract},
        2: {"id": 2, "step": "loop_gate", "session_id": "chat:1", "output": {"accepted": [], "rejected": []}},
    }
    if query_llm is not None:
        rows[3] = {
            "id": 3,
            "step": "loop_query",
            "session_id": "chat:1",
            "output": {"answer_source": "llm", "fallback_reason": None, "person_id": 1, "llm": query_llm},
        }
    return rows


def _server(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path in ("/auth/signup", "/auth/login"):
        return httpx.Response(200, json={}, headers={"set-cookie": "session=s; HttpOnly"})
    if path == "/chat":
        if "Idempotency-Key" not in request.headers:
            return httpx.Response(400, json={"detail": {"code": "idempotency_key_missing"}})
        return httpx.Response(200, json={"reply": "r", "stored": [], "stop_reason": "end_turn", "trace_ids": [1, 2, 3]})
    if path == "/persons":
        return httpx.Response(200, json=[{"id": 1}])
    if path == "/persons/1":
        return httpx.Response(200, json={"timeline": [{"id": 1}, {"id": 2}, {"id": 3}]})
    return httpx.Response(404)


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    def install(rows: dict[int, dict[str, Any]]) -> argparse.Namespace:
        monkeypatch.setattr(probe, "client", lambda base: httpx.Client(base_url=base, transport=httpx.MockTransport(_server)))
        monkeypatch.setattr(probe, "read_traces", lambda ids, container: rows)
        (tmp_path / "answer-card.txt").write_text("user\npw\n", encoding="utf-8")
        return argparse.Namespace(label="before", base="http://localhost:8000", container="c", secrets_dir=str(tmp_path))

    return install


def _emitted(out: str, tag: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith(tag + " ")]


def test_recognition_records_trials_answered_by_the_requested_model(serve: Any, capsys: pytest.CaptureFixture[str]) -> None:
    args = serve(_rows(_llm("gpt-6-luna-2026-11-30", "gpt-6-luna"), {"model": "gpt-6-luna"}))
    probe.run_recognition(args)
    assert len(_emitted(capsys.readouterr().out, "TRIAL")) == probe.REPEAT_RECOGNITION * len(probe.load_heldout())


def test_recognition_records_trials_whose_rows_carry_no_llm(serve: Any, capsys: pytest.CaptureFixture[str]) -> None:
    args = serve(_rows(None))
    probe.run_recognition(args)
    assert len(_emitted(capsys.readouterr().out, "TRIAL")) == probe.REPEAT_RECOGNITION * len(probe.load_heldout())


def test_recognition_stops_when_another_model_answered(serve: Any, capsys: pytest.CaptureFixture[str]) -> None:
    args = serve(_rows(_llm("gpt-5.6-luna", "gpt-6-luna")))
    with pytest.raises(probe.ProbeError, match=r"gpt-5\.6-luna.*gpt-6-luna"):
        probe.run_recognition(args)
    assert _emitted(capsys.readouterr().out, "TRIAL") == []


def test_recognition_stops_when_the_fallback_answered(serve: Any, capsys: pytest.CaptureFixture[str]) -> None:
    args = serve(_rows(_llm("gpt-6-luna", "gpt-6-luna", fallback_used=True)))
    with pytest.raises(probe.ProbeError, match=r"gpt-6-luna.*gpt-6-luna"):
        probe.run_recognition(args)
    assert _emitted(capsys.readouterr().out, "TRIAL") == []


def test_answer_records_answers_from_the_requested_model(serve: Any, capsys: pytest.CaptureFixture[str]) -> None:
    args = serve(_rows(_llm("gpt-6-luna", "gpt-6-luna"), _llm("gpt-6-luna-2026-11-30", "gpt-6-luna")))
    probe.run_answer(args)
    assert _emitted(capsys.readouterr().out, "ANSWER")


def test_answer_stops_when_the_query_was_answered_by_the_fallback(serve: Any, capsys: pytest.CaptureFixture[str]) -> None:
    args = serve(_rows(_llm("gpt-6-luna", "gpt-6-luna"), _llm("gpt-4o-mini", "gpt-6-luna", fallback_used=True)))
    with pytest.raises(probe.ProbeError, match=r"gpt-4o-mini.*gpt-6-luna"):
        probe.run_answer(args)
    assert _emitted(capsys.readouterr().out, "ANSWER") == []
