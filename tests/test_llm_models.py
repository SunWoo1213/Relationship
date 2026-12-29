from __future__ import annotations

import json
import typing
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

import httpx
import openai
import pytest
from openai.types.shared import ReasoningEffort

from app.agent.propose import OpenAIProposer
from app.agent.respond import OpenAIQueryAnswerer
from app.api.schemas import PersonBasicOut, PersonCardOut
from app.briefing.compose import OpenAIBriefingComposer
from app.briefing.types import BriefingInput
from app.er.judge import OpenAIJudge
from app.er.types import ScoredCandidate
from app.llm.models import MODEL_PARAMS, SELECTABLE_MODELS, base_model_name, chosen_model, model_params
from app.memory.extract import ExtractEvent, OpenAIFactExtractor
from evaluation.resolvers.llm_single import OpenAISingleCaller

NOW = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)
CODE_DEFAULT = "gpt-6-luna"
FAKE_KEY = "FAKE-TEST-ONLY-NOT-A-REAL-KEY-4f21"


class _Sent(Exception):
    pass


class _RecordingClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.chat = self
        self.completions = self

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        raise _Sent


@dataclass(frozen=True)
class Site:
    name: str
    factory: Callable[..., Any]
    call: Callable[[Any], Any]
    base_keys: frozenset[str]
    per_call_env: str | None


_APP_BASE = frozenset({"model", "messages", "tools", "tool_choice"})

_CANDIDATE = ScoredCandidate(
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

SITES = [
    Site(
        "judge",
        OpenAIJudge,
        lambda c: c.judge("팀장", "팀장이랑 저녁 먹었어", [_CANDIDATE]),
        _APP_BASE,
        "LLM_MODEL_JUDGE",
    ),
    Site(
        "propose",
        OpenAIProposer,
        lambda c: c.propose("팀장이랑 저녁 먹었어", NOW),
        _APP_BASE,
        "LLM_MODEL_PROPOSE",
    ),
    Site(
        "extract",
        OpenAIFactExtractor,
        lambda c: c.extract("김민수", [], [_EVENT]),
        _APP_BASE,
        "LLM_MODEL_EXTRACT",
    ),
    Site(
        "respond",
        OpenAIQueryAnswerer,
        lambda c: c.answer("팀장 요즘 어때?", _CARD, NOW),
        _APP_BASE,
        "LLM_MODEL_RESPOND",
    ),
    Site(
        "compose",
        OpenAIBriefingComposer,
        lambda c: c.compose(_BRIEFING_INPUT),
        _APP_BASE,
        "LLM_MODEL_COMPOSE",
    ),
    Site(
        "eval_single",
        OpenAISingleCaller,
        lambda c: c.complete("시스템", "사용자"),
        _APP_BASE | {"temperature"},
        "LLM_MODEL_JUDGE",
    ),
]
SITES_WITH_PER_CALL_ENV = [s for s in SITES if s.per_call_env is not None]

_ALL_MODEL_ENVS = ["OPENAI_MODEL"] + [s.per_call_env for s in SITES_WITH_PER_CALL_ENV]


@pytest.fixture(autouse=True)
def _clean_model_env(monkeypatch):
    for name in _ALL_MODEL_ENVS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_TIMEZONE", "Asia/Seoul")


def _send(site: Site, **factory_kwargs: Any) -> dict[str, Any]:
    client = _RecordingClient()
    instance = site.factory(client=client, **factory_kwargs)
    return _call(site, instance, client)


def _call(site: Site, instance: Any, client: _RecordingClient) -> dict[str, Any]:
    with pytest.raises(_Sent):
        site.call(instance)
    assert len(client.calls) == 1
    return client.calls[0]


def _extras(site: Site, sent: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in sent.items() if k not in site.base_keys}


_ids = [s.name for s in SITES]
_per_call_ids = [s.name for s in SITES_WITH_PER_CALL_ENV]


@pytest.mark.parametrize("site", SITES, ids=_ids)
def test_sends_code_default_with_its_table_arguments_when_nothing_is_set(site):
    sent = _send(site)
    assert sent["model"] == CODE_DEFAULT
    assert _extras(site, sent) == {"reasoning_effort": "none"}


@pytest.mark.parametrize("site", SITES, ids=_ids)
def test_empty_openai_model_counts_as_unset(site, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "")
    sent = _send(site)
    assert sent["model"] == CODE_DEFAULT


@pytest.mark.parametrize("site", SITES, ids=_ids)
def test_openai_model_is_read_at_call_time(site, monkeypatch):
    client = _RecordingClient()
    instance = site.factory(client=client)
    monkeypatch.setenv("OPENAI_MODEL", "gpt-custom-1")
    sent = _call(site, instance, client)
    assert sent["model"] == "gpt-custom-1"


@pytest.mark.parametrize("site", SITES_WITH_PER_CALL_ENV, ids=_per_call_ids)
def test_per_call_setting_beats_openai_model(site, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    monkeypatch.setenv(site.per_call_env, "gpt-6-luna")
    sent = _send(site)
    assert sent["model"] == "gpt-6-luna"
    assert _extras(site, sent) == {"reasoning_effort": "none"}


@pytest.mark.parametrize("site", SITES_WITH_PER_CALL_ENV, ids=_per_call_ids)
def test_empty_per_call_setting_counts_as_unset(site, monkeypatch):
    monkeypatch.setenv(site.per_call_env, "")
    sent = _send(site)
    assert sent["model"] == CODE_DEFAULT


@pytest.mark.parametrize("model", ["gpt-4o-mini", "gpt-5.4-mini", "gpt-custom-1"])
@pytest.mark.parametrize("site", SITES, ids=_ids)
def test_model_without_table_arguments_gets_nothing_extra(site, model, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", model)
    sent = _send(site)
    assert sent["model"] == model
    assert _extras(site, sent) == {}


@pytest.mark.parametrize("site", SITES, ids=_ids)
def test_explicit_model_argument_also_gets_table_arguments(site):
    sent = _send(site, model="gpt-6-luna")
    assert sent["model"] == "gpt-6-luna"
    assert _extras(site, sent) == {"reasoning_effort": "none"}


def test_every_table_row_is_accepted_by_the_installed_openai_sdk():
    table = MODEL_PARAMS
    assert table, "표가 비어 있다"
    allowed_efforts = set(typing.get_args(typing.get_args(ReasoningEffort)[0]))

    for model, params in table.items():
        bodies: list[dict[str, Any]] = []

        def handler(
            request: httpx.Request,
            bodies: list[dict[str, Any]] = bodies,
            model: str = model,
        ) -> httpx.Response:
            bodies.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={"id": "x", "object": "chat.completion", "created": 0, "model": model, "choices": []},
            )

        client = openai.OpenAI(
            api_key=FAKE_KEY,
            max_retries=0,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": "x"}], **params
        )

        expected = {k: v for k, v in params.items() if k != "extra_body"}
        expected.update(params.get("extra_body", {}))
        body = bodies[0]
        assert {k: body.get(k) for k in expected} == expected, model
        if "reasoning_effort" in params:
            assert params["reasoning_effort"] in allowed_efforts, model


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("gpt-6-luna-2027-03-01", "gpt-6-luna"),
        ("gpt-4o-mini-2024-07-18", "gpt-4o-mini"),
        ("unknown-model-2027-01-01", "unknown-model"),
        ("gpt-6-luna", "gpt-6-luna"),
        ("gpt-4o-mini", "gpt-4o-mini"),
    ],
)
def test_base_model_name_drops_one_trailing_date(name, expected):
    assert base_model_name(name) == expected


@pytest.mark.parametrize(
    "name",
    [
        "gpt-6-luna-2027-03-01\n",
        "gpt-6-luna-２０２７-０３-０１",
        "gpt-6-luna-٢٠٢٧-٠٣-٠١",
        "gpt-6-luna-2027-3-1",
        "gpt-6-luna-20270301",
        "gpt-6-luna-2027-03-01-preview",
        "gpt-6-luna-2027-03",
        "-2027-03-01",
        "2027-03-01",
        "",
    ],
)
def test_base_model_name_leaves_everything_else_unchanged(name):
    assert base_model_name(name) == name


def test_base_model_name_drops_only_the_last_date():
    assert base_model_name("m-2026-01-01-2027-03-01") == "m-2026-01-01"


def test_dated_name_gets_the_arguments_of_its_base_model():
    assert model_params("gpt-6-luna-2027-03-01") == MODEL_PARAMS["gpt-6-luna"]
    assert model_params("gpt-4o-mini-2024-07-18") == MODEL_PARAMS["gpt-4o-mini"]


@pytest.mark.parametrize(
    "name",
    ["gpt-6-luna-mini", "gpt-6", "gpt-6-luna-2027-03-01\n", "GPT-6-LUNA", "gpt-6-luna "],
)
def test_names_that_only_resemble_a_table_model_get_nothing_extra(name):
    assert model_params(name) == {}


@pytest.mark.parametrize("site", SITES, ids=_ids)
def test_dated_model_is_sent_as_written_with_its_base_arguments(site, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-6-luna-2027-03-01")
    sent = _send(site)
    assert sent["model"] == "gpt-6-luna-2027-03-01"
    assert _extras(site, sent) == MODEL_PARAMS["gpt-6-luna"]


@pytest.mark.parametrize("model", ["gpt-5.6-luna", "gpt-5.6-luna-2026-11-05"])
@pytest.mark.parametrize("site", SITES, ids=_ids)
def test_fallback_candidate_is_sent_with_reasoning_off(site, model, monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", model)
    sent = _send(site)
    assert sent["model"] == model
    assert _extras(site, sent) == {"reasoning_effort": "none"}


def test_selectable_models_are_the_three_owner_chosen_names_in_order():
    assert SELECTABLE_MODELS == ("gpt-6-luna", "gpt-5.6-luna", "gpt-5.4-mini")


def test_every_selectable_model_has_a_table_row():
    assert [m for m in SELECTABLE_MODELS if m not in MODEL_PARAMS] == []


@pytest.mark.parametrize("stored", ["gpt-6-luna", "gpt-5.6-luna", "gpt-5.4-mini"])
def test_chosen_model_keeps_a_selectable_name(stored):
    assert chosen_model(stored) == stored


@pytest.mark.parametrize(
    "stored",
    [
        None,
        "",
        "gpt-4o-mini",
        "gpt-5.4-mini-2026-03-17",
        "gpt-6-luna-2027-03-01",
        "gpt-custom-1",
        "GPT-6-LUNA",
        "gpt-6-luna ",
    ],
    ids=["none", "empty", "table_only", "dated_mini", "dated_luna", "unknown", "upper_case", "trailing_space"],
)
def test_chosen_model_means_server_default_for_anything_else(stored):
    assert chosen_model(stored) is None
