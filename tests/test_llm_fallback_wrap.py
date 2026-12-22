from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

import httpx
import openai
import pytest

from app.agent.propose import PROPOSAL_TOOL_NAME, FakeProposer, OpenAIProposer, proposer_from_env
from app.agent.respond import (
    QUERY_ANSWER_TOOL_NAME,
    FakeQueryAnswerer,
    OpenAIQueryAnswerer,
    answerer_from_env,
)
from app.api.schemas import PersonBasicOut, PersonCardOut
from app.briefing.compose import (
    BRIEFING_TOOL_NAME,
    FakeBriefingComposer,
    OpenAIBriefingComposer,
    composer_from_env,
    validate_briefing,
)
from app.briefing.types import BriefingInput
from app.er.judge import judge_from_env
from app.er.types import JudgeUnavailable, ScoredCandidate
from app.memory.extract import (
    FACTS_TOOL_NAME,
    ExtractEvent,
    FakeFactExtractor,
    OpenAIFactExtractor,
    extractor_from_env,
)
from evaluation.resolvers.llm_single import caller_from_env
from tests.fake_openai_server import SCHEMA_FAILURE, Failure, answering_model, fake_openai_env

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
    from_env: Callable[[dict[str, str]], Any]


STEPS = [
    Step(
        "propose",
        OpenAIProposer,
        PROPOSAL_TOOL_NAME,
        {"tool_calls": []},
        lambda s: s.propose("팀장이랑 저녁 먹었어", NOW),
        FakeProposer,
        proposer_from_env,
    ),
    Step(
        "extract",
        OpenAIFactExtractor,
        FACTS_TOOL_NAME,
        {"facts": []},
        lambda s: s.extract("김민수", [], [_EVENT]),
        FakeFactExtractor,
        extractor_from_env,
    ),
    Step(
        "respond",
        OpenAIQueryAnswerer,
        QUERY_ANSWER_TOOL_NAME,
        {"answer": "요즘 바쁘대요."},
        lambda s: s.answer("팀장 요즘 어때?", _CARD, NOW),
        FakeQueryAnswerer,
        answerer_from_env,
    ),
    Step(
        "compose",
        OpenAIBriefingComposer,
        BRIEFING_TOOL_NAME,
        {"pattern_sentences": [], "lines": [], "suggestion": None},
        lambda s: validate_briefing(_BRIEFING_INPUT, s.compose(_BRIEFING_INPUT))[0],
        FakeBriefingComposer,
        composer_from_env,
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


FALLBACK_MODEL = "gpt-5.6-luna"
FALLBACK_ENV = {"LLM_PROVIDER": "openai", "LLM_FALLBACK_MODEL": FALLBACK_MODEL}
BOTH_FAILED = re.compile(r"api_error\+fallback:api_error@\d+ms")
FAKE_SERVER_DELAY_MS = 20
_CANDIDATE = ScoredCandidate(
    person_id=1,
    display_name="김민수",
    aliases=["팀장"],
    relation_tag="직장",
    hierarchy="동",
    s_emb=0.5,
    rule_flags={"exact_alias": True},
)


@pytest.fixture()
def server(monkeypatch):
    with fake_openai_env(monkeypatch) as fake:
        yield fake


def _sent(server) -> list[tuple[str, str | None]]:
    return [(body["model"], body.get("reasoning_effort")) for body in server.requests]


@pytest.mark.parametrize("step", STEPS, ids=lambda s: s.name)
def test_allowed_error_is_answered_by_the_fallback_model(step, server):
    server.failures[REQUESTED_MODEL] = Failure(503)
    server.delay_ms = FAKE_SERVER_DELAY_MS

    result = step.call(step.from_env(FALLBACK_ENV))

    assert _sent(server) == [(REQUESTED_MODEL, "none"), (REQUESTED_MODEL, "none"), (FALLBACK_MODEL, "none")]
    assert result.model == answering_model(FALLBACK_MODEL)
    assert result.llm_call.requested_model == REQUESTED_MODEL
    assert result.llm_call.fallback_used is True
    assert result.llm_call.primary_error == "api_error"
    assert result.llm_call.elapsed_ms >= 3 * FAKE_SERVER_DELAY_MS


@pytest.mark.parametrize("step", STEPS, ids=lambda s: s.name)
@pytest.mark.parametrize(
    ("failure", "reason", "sends"),
    [
        (Failure(400, "invalid_request_error"), "api_error", 1),
        (Failure(404, "model_not_found"), "api_error", 1),
        (Failure(429, "insufficient_quota"), "rate_limit", 2),
        (SCHEMA_FAILURE, "schema", 1),
    ],
    ids=["400", "404", "billing-429", "schema"],
)
def test_error_outside_the_allowlist_is_raised_without_a_fallback_send(step, server, failure, reason, sends):
    server.failures[REQUESTED_MODEL] = failure

    with pytest.raises(JudgeUnavailable) as info:
        step.call(step.from_env(FALLBACK_ENV))

    assert str(info.value) == reason
    assert [model for model, _ in _sent(server)] == [REQUESTED_MODEL] * sends


@pytest.mark.parametrize("step", STEPS, ids=lambda s: s.name)
def test_both_failing_raises_with_both_reasons(step, server):
    server.failures[REQUESTED_MODEL] = Failure(503)
    server.failures[FALLBACK_MODEL] = Failure(503)

    with pytest.raises(JudgeUnavailable) as info:
        step.call(step.from_env(FALLBACK_ENV))

    assert BOTH_FAILED.fullmatch(str(info.value))
    assert [model for model, _ in _sent(server)] == [REQUESTED_MODEL, REQUESTED_MODEL, FALLBACK_MODEL]


@pytest.mark.parametrize("step", STEPS, ids=lambda s: s.name)
@pytest.mark.parametrize(
    "env",
    [
        {"LLM_PROVIDER": "openai"},
        {"LLM_PROVIDER": "openai", "LLM_FALLBACK_MODEL": "gpt-5.4-mini"},
        {"LLM_PROVIDER": "openai", "LLM_FALLBACK_MODEL": "off"},
    ],
    ids=["unset", "not-in-table", "off"],
)
def test_no_usable_fallback_setting_keeps_todays_behaviour(step, server, env):
    server.failures[REQUESTED_MODEL] = Failure(503)

    with pytest.raises(JudgeUnavailable) as info:
        step.call(step.from_env(env))

    assert str(info.value) == "api_error"
    assert [model for model, _ in _sent(server)] == [REQUESTED_MODEL, REQUESTED_MODEL]


def test_should_retry_false_still_falls_back(server):
    server.failures[REQUESTED_MODEL] = Failure(503, headers={"x-should-retry": "false"})

    result = STEPS[0].call(proposer_from_env(FALLBACK_ENV))

    assert [model for model, _ in _sent(server)] == [REQUESTED_MODEL, FALLBACK_MODEL]
    assert result.llm_call.primary_error == "api_error"


@pytest.mark.parametrize(
    "call",
    [
        lambda: judge_from_env().judge("팀장", "팀장이랑 저녁 먹었어", [_CANDIDATE]),
        lambda: caller_from_env().complete("system", "user"),
    ],
    ids=["er-judge", "baseline-caller"],
)
def test_judge_and_evaluation_callers_are_never_wrapped(server, monkeypatch, call):
    monkeypatch.setenv("LLM_FALLBACK_MODEL", FALLBACK_MODEL)
    monkeypatch.setenv("LLM_FALLBACK_MODEL_JUDGE", FALLBACK_MODEL)
    server.failures[REQUESTED_MODEL] = Failure(503)

    with pytest.raises(JudgeUnavailable) as info:
        call()

    assert str(info.value) == "api_error"
    assert [model for model, _ in _sent(server)] == [REQUESTED_MODEL, REQUESTED_MODEL]


@pytest.mark.parametrize(
    ("builder", "model_env"),
    [
        ("app.agent.propose:proposer_from_env", "LLM_MODEL_PROPOSE"),
        ("app.memory.extract:extractor_from_env", "LLM_MODEL_EXTRACT"),
        ("app.agent.respond:answerer_from_env", "LLM_MODEL_RESPOND"),
        ("app.briefing.compose:composer_from_env", "LLM_MODEL_COMPOSE"),
    ],
)
def test_step_whose_primary_is_the_fallback_model_is_not_wrapped(builder, model_env, monkeypatch):
    import importlib

    from app.llm.fallback import FallbackStep

    module, name = builder.split(":")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv(model_env, "gpt-5.6-luna")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "gpt-5.6-luna")
    step = getattr(importlib.import_module(module), name)()
    assert not isinstance(step, FallbackStep)
