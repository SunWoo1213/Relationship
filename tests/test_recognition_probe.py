from __future__ import annotations

import argparse
import uuid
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


CARD_SPEC = {"relation": "직장"}
ASKS = {"question_id": 7, "kind": "identity", "options": ["민수", "아니요, 다른 사람이에요"]}


def _card_client(answer: httpx.Response) -> tuple[httpx.Client, list[httpx.Request]]:
    pressed: list[httpx.Request] = []

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/chat":
            return httpx.Response(200, json={"stored": {"events": 0}, "pending_question": ASKS})
        pressed.append(request)
        return answer

    return httpx.Client(base_url="http://localhost:8000", transport=httpx.MockTransport(server)), pressed


def test_setting_up_the_card_sends_a_new_key_with_every_chip_answer(capsys: pytest.CaptureFixture[str]) -> None:
    saved = {"turn": {"status": "done"}, "stored": {"events": 1}, "pending_question": None}
    client, pressed = _card_client(httpx.Response(200, json=saved))

    probe.setup_answer_card(client, CARD_SPEC, ["민수랑 밥", "민수랑 회의"], created=True)

    assert [request.url.path for request in pressed] == ["/answers/7", "/answers/7"]
    assert len({str(uuid.UUID(request.headers["Idempotency-Key"])) for request in pressed}) == 2
    assert len(_emitted(capsys.readouterr().out, "SETUP")) == 2


@pytest.mark.parametrize(
    "refused",
    [
        httpx.Response(400, json={"detail": {"code": "idempotency_key_missing"}}),
        httpx.Response(202, json={"turn": {"status": "running", "error": None}, "stored": None}),
        httpx.Response(200, json={"turn": {"status": "failed", "error": "ai_unavailable"}, "stored": None}),
    ],
)
def test_setting_up_the_card_stops_when_a_chip_answer_was_not_saved(
    refused: httpx.Response, capsys: pytest.CaptureFixture[str]
) -> None:
    client, _ = _card_client(refused)

    with pytest.raises(probe.ProbeError, match=str(refused.status_code)):
        probe.setup_answer_card(client, CARD_SPEC, ["민수랑 밥"], created=True)

    assert _emitted(capsys.readouterr().out, "SETUP") == []
