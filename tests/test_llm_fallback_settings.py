from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.settings import fallback_model

STEP = "LLM_FALLBACK_MODEL_PROPOSE"
GLOBAL = "LLM_FALLBACK_MODEL"
ENV_EXAMPLE = Path(__file__).resolve().parents[1] / ".env.example"


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, None),
        ({GLOBAL: "gpt-5.6-luna"}, "gpt-5.6-luna"),
        ({STEP: "gpt-5.6-luna"}, "gpt-5.6-luna"),
        ({STEP: "gpt-5.6-luna", GLOBAL: "gpt-4o-mini"}, "gpt-5.6-luna"),
        ({STEP: "", GLOBAL: "gpt-5.6-luna"}, "gpt-5.6-luna"),
        ({STEP: "off", GLOBAL: "gpt-5.6-luna"}, None),
        ({GLOBAL: "off"}, None),
        ({STEP: "", GLOBAL: "off"}, None),
        ({STEP: "gpt-5.6-luna", GLOBAL: "off"}, "gpt-5.6-luna"),
        ({GLOBAL: "gpt-5.6-luna-2027-01-01"}, "gpt-5.6-luna-2027-01-01"),
        ({GLOBAL: "gpt-4.1"}, None),
        ({GLOBAL: "gpt-5.4-mini"}, "gpt-5.4-mini"),
        ({GLOBAL: "gpt-5.6-lunaa"}, None),
        ({STEP: "gpt-4.1", GLOBAL: "gpt-5.6-luna"}, None),
        ({"LLM_FALLBACK_MODEL_EXTRACT": "gpt-5.6-luna"}, None),
    ],
    ids=[
        "nothing",
        "global_only",
        "step_only",
        "step_beats_global",
        "empty_step_is_unset",
        "step_off_beats_global_model",
        "global_off",
        "empty_step_then_global_off",
        "step_model_beats_global_off",
        "dated_name_kept_as_given",
        "name_not_in_table",
        "selectable_model_is_in_table",
        "typo",
        "step_name_not_in_table_beats_global_model",
        "other_steps_setting_is_ignored",
    ],
)
def test_fallback_model_for_openai(env, expected):
    assert fallback_model(STEP, env, "openai") == expected


@pytest.mark.parametrize("provider", ["anthropic", "gemini"])
def test_no_fallback_when_provider_is_not_openai(provider):
    env = {STEP: "gpt-5.6-luna", GLOBAL: "gpt-5.6-luna"}
    assert fallback_model(STEP, env, provider) is None


def test_only_the_passed_env_is_read(monkeypatch):
    monkeypatch.setenv(GLOBAL, "gpt-5.6-luna")
    monkeypatch.setenv(STEP, "gpt-5.6-luna")
    assert fallback_model(STEP, {}, "openai") is None


def test_env_example_lists_fallback_keys_with_no_judge_key():
    text = ENV_EXAMPLE.read_text(encoding="utf-8")
    lines = re.findall(r"^(LLM_FALLBACK_MODEL\w*)=(.*)$", text, re.M)
    assert lines == [
        ("LLM_FALLBACK_MODEL", ""),
        ("LLM_FALLBACK_MODEL_PROPOSE", ""),
        ("LLM_FALLBACK_MODEL_EXTRACT", ""),
        ("LLM_FALLBACK_MODEL_RESPOND", ""),
        ("LLM_FALLBACK_MODEL_COMPOSE", ""),
    ]


@pytest.mark.parametrize("primary", ["gpt-5.6-luna", "gpt-5.6-luna-2026-11-05"])
def test_no_fallback_to_the_primary_model_itself(primary):
    env = {"LLM_FALLBACK_MODEL": "gpt-5.6-luna"}
    assert fallback_model(STEP, env, "openai", primary=primary) is None


def test_fallback_to_a_different_model_than_the_primary():
    env = {"LLM_FALLBACK_MODEL": "gpt-5.6-luna"}
    assert fallback_model(STEP, env, "openai", primary="gpt-6-luna") == "gpt-5.6-luna"
