from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

import httpx
import openai
import pytest

from app.agent.propose import PROPOSAL_TOOL_NAME, FakeProposer, OpenAIProposer
from app.agent.respond import QUERY_ANSWER_TOOL_NAME, FakeQueryAnswerer, OpenAIQueryAnswerer
from app.api.schemas import PersonBasicOut, PersonCardOut
from app.briefing.compose import (
    BRIEFING_TOOL_NAME,
    FakeBriefingComposer,
    OpenAIBriefingComposer,
    validate_briefing,
)
from app.briefing.types import BriefingInput
from app.memory.extract import FACTS_TOOL_NAME, ExtractEvent, FakeFactExtractor, OpenAIFactExtractor

NOW = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)
FAKE_KEY = "FAKE-TEST-ONLY-NOT-A-REAL-KEY-4f21"
REQUESTED_MODEL = "gpt-6-luna"
ANSWERING_MODEL = "gpt-6-luna-2027-01-01"
SERVER_DELAY_MS = 30

_CARD = PersonCardOut(
    person=PersonBasicOut(id=1, display_name="김민수", relation_tag="직장", hierarchy="동"),
    aliases=["팀장"],
    last_contact_at=NOW,
    facts=[],
    patterns=[],
    timeline=[],
    upcoming_schedules=[],
)
_BRIEFING_INPUT = BriefingInput(schedule_id=1, person_id=1, scheduled_at=NOW, title="저녁 약속")
_EVENT = ExtractEvent(
    id=1, type="meal", content="팀장과 저녁", raw_utterance="팀장이랑 저녁 먹었어", occurred_at=NOW
)


@dataclass(frozen=True)
class Step:
    name: str
    openai_class: Callable[..., Any]
    tool_name: str
    tool_args: dict[str, Any]
    call: Callable[[Any], Any]
    fake: Callable[[], Any]


STEPS = [
    Step(
        "propose",
        OpenAIProposer,
        PROPOSAL_TOOL_NAME,
        {"tool_calls": []},
        lambda s: s.propose("팀장이랑 저녁 먹었어", NOW),
        FakeProposer,
    ),
    Step(
        "extract",
        OpenAIFactExtractor,
        FACTS_TOOL_NAME,
        {"facts": []},
        lambda s: s.extract("김민수", [], [_EVENT]),
        FakeFactExtractor,
    ),
    Step(
        "respond",
        OpenAIQueryAnswerer,
        QUERY_ANSWER_TOOL_NAME,
        {"answer": "요즘 바쁘대요."},
        lambda s: s.answer("팀장 요즘 어때?", _CARD, NOW),
        FakeQueryAnswerer,
    ),
    Step(
        "compose",
        OpenAIBriefingComposer,
        BRIEFING_TOOL_NAME,
        {"pattern_sentences": [], "lines": [], "suggestion": None},
        lambda s: validate_briefing(_BRIEFING_INPUT, s.compose(_BRIEFING_INPUT))[0],
        FakeBriefingComposer,
    ),
]


@pytest.fixture(autouse=True)
def _clean_model_env(monkeypatch):
    for name in [
        "OPENAI_MODEL",
        "LLM_MODEL_PROPOSE",
        "LLM_MODEL_EXTRACT",
        "LLM_MODEL_RESPOND",
        "LLM_MODEL_COMPOSE",
    ]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_TIMEZONE", "Asia/Seoul")


def _server(step: Step, sent_models: list[str]) -> openai.OpenAI:
    def handler(request: httpx.Request) -> httpx.Response:
        sent_models.append(json.loads(request.content)["model"])
        time.sleep(SERVER_DELAY_MS / 1000)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-x",
                "object": "chat.completion",
                "created": 0,
                "model": ANSWERING_MODEL,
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
                                    "function": {
                                        "name": step.tool_name,
                                        "arguments": json.dumps(step.tool_args),
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            },
        )

    return openai.OpenAI(
        api_key=FAKE_KEY,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


@pytest.mark.parametrize("step", STEPS, ids=lambda s: s.name)
def test_result_records_requested_and_answering_model(step):
    sent_models: list[str] = []

    result = step.call(step.openai_class(client=_server(step, sent_models)))

    assert sent_models == [REQUESTED_MODEL]
    assert result.model == ANSWERING_MODEL
    assert result.llm_call.requested_model == REQUESTED_MODEL
    assert result.llm_call.fallback_used is False
    assert result.llm_call.primary_error is None
    assert isinstance(result.llm_call.elapsed_ms, int)
    assert result.llm_call.elapsed_ms >= SERVER_DELAY_MS


@pytest.mark.parametrize("step", STEPS, ids=lambda s: s.name)
def test_fake_step_results_carry_no_call_record(step):
    result = step.call(step.fake())

    assert result.model is None
    assert result.llm_call is None
