from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Callable

import anthropic
import httpx
import httpx2
import openai
import pytest

from app.agent.propose import OpenAIProposer
from app.er.judge import OpenAIJudge, call_with_error_mapping
from app.er.types import JudgeUnavailable, ScoredCandidate
from app.llm.fallback import should_fall_back

NOW = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)
FAKE_KEY = "FAKE-TEST-ONLY-NOT-A-REAL-KEY-4f21"

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def _app_timezone(monkeypatch):
    monkeypatch.setenv("APP_TIMEZONE", "Asia/Seoul")


def _openai_client(handler: Handler) -> openai.OpenAI:
    return openai.OpenAI(
        api_key=FAKE_KEY,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def _error(status: int, *, type_: str | None, code: str | None, headers=None) -> Handler:
    body = {"error": {"message": "m", "type": type_, "code": code}}
    return lambda request: httpx.Response(status, json=body, headers=headers or {})


def _raises(exc: Exception) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    return handler


def _completion(tool_arguments: str | None) -> Handler:
    message: dict = {"role": "assistant", "content": None}
    if tool_arguments is not None:
        message["tool_calls"] = [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "f", "arguments": tool_arguments},
            }
        ]
    body = {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-6-luna",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    }
    return lambda request: httpx.Response(200, json=body)


def _proposer_failure(handler: Handler) -> JudgeUnavailable:
    proposer = OpenAIProposer(model="gpt-6-luna", client=_openai_client(handler))
    with pytest.raises(JudgeUnavailable) as info:
        proposer.propose("팀장이랑 저녁 먹었어", NOW)
    return info.value


def _judge_out_of_range() -> JudgeUnavailable:
    candidate = ScoredCandidate(
        person_id=1,
        display_name="김민수",
        aliases=["팀장"],
        relation_tag="직장",
        hierarchy="동",
        s_emb=0.5,
        rule_flags={"exact_alias": True},
        rule_checked=2,
        rule_passed=2,
        s_rule=1.0,
        passed_rules=True,
    )
    arguments = json.dumps({"matched_person_id": 99, "s_llm": 0.9, "reason": "r"})
    judge = OpenAIJudge(model="gpt-6-luna", client=_openai_client(_completion(arguments)))
    with pytest.raises(JudgeUnavailable) as info:
        judge.judge("팀장", "팀장이랑 저녁 먹었어", [candidate])
    return info.value


def _anthropic_failure(status: int) -> JudgeUnavailable:
    body = {"type": "error", "error": {"type": "overloaded_error", "message": "m"}}
    client = anthropic.Anthropic(
        api_key=FAKE_KEY,
        max_retries=0,
        http_client=httpx2.Client(
            transport=httpx2.MockTransport(lambda request: httpx2.Response(status, json=body))
        ),
    )
    with pytest.raises(JudgeUnavailable) as info:
        call_with_error_mapping(
            anthropic,
            lambda: client.messages.create(
                model="claude-x", max_tokens=1, messages=[{"role": "user", "content": "x"}]
            ),
        )
    return info.value


def _from_value_error() -> JudgeUnavailable:
    try:
        raise JudgeUnavailable("schema") from ValueError("bad")
    except JudgeUnavailable as exc:
        return exc


FALLS_BACK = {
    "429 rate_limit_exceeded": lambda: _proposer_failure(
        _error(429, type_="requests", code="rate_limit_exceeded")
    ),
    "429 slow_down": lambda: _proposer_failure(_error(429, type_="requests", code="slow_down")),
    "500": lambda: _proposer_failure(_error(500, type_="server_error", code=None)),
    "502": lambda: _proposer_failure(_error(502, type_="server_error", code=None)),
    "503": lambda: _proposer_failure(
        _error(503, type_="service_unavailable", code="server_is_overloaded")
    ),
    "503 x-should-retry false": lambda: _proposer_failure(
        _error(503, type_="server_error", code=None, headers={"x-should-retry": "false"})
    ),
    "read timeout": lambda: _proposer_failure(_raises(httpx.ReadTimeout("slow"))),
    "connection error": lambda: _proposer_failure(_raises(httpx.ConnectError("down"))),
}

STAYS = {
    "429 credit_balance_exhausted": lambda: _proposer_failure(
        _error(429, type_="insufficient_quota", code="credit_balance_exhausted")
    ),
    "429 insufficient_quota without code": lambda: _proposer_failure(
        _error(429, type_="insufficient_quota", code=None)
    ),
    "429 without body": lambda: _proposer_failure(lambda request: httpx.Response(429)),
    "429 unknown code": lambda: _proposer_failure(
        _error(429, type_="requests", code="quota_something_new")
    ),
    "429 rate_limit_exceeded as type only": lambda: _proposer_failure(
        _error(429, type_="rate_limit_exceeded", code=None)
    ),
    "400": lambda: _proposer_failure(
        _error(400, type_="invalid_request_error", code="unsupported_parameter")
    ),
    "401": lambda: _proposer_failure(
        _error(401, type_="invalid_request_error", code="invalid_api_key")
    ),
    "403": lambda: _proposer_failure(_error(403, type_="invalid_request_error", code=None)),
    "404 model_not_found": lambda: _proposer_failure(
        _error(404, type_="invalid_request_error", code="model_not_found")
    ),
    "408": lambda: _proposer_failure(_error(408, type_="invalid_request_error", code=None)),
    "409": lambda: _proposer_failure(_error(409, type_="invalid_request_error", code=None)),
    "schema without tool call": lambda: _proposer_failure(_completion(None)),
    "schema from unparsable arguments": lambda: _proposer_failure(_completion("{not json")),
    "schema from ValueError": _from_value_error,
    "out_of_range_id": _judge_out_of_range,
    "anthropic 503": lambda: _anthropic_failure(503),
}


@pytest.mark.parametrize("make", FALLS_BACK.values(), ids=FALLS_BACK.keys())
def test_transient_provider_failure_falls_back(make):
    assert should_fall_back(make()) is True


@pytest.mark.parametrize("make", STAYS.values(), ids=STAYS.keys())
def test_failure_outside_the_allowlist_does_not_fall_back(make):
    assert should_fall_back(make()) is False
