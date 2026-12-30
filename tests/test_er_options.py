from __future__ import annotations

import json
import unicodedata
from pathlib import Path

import app.db
from app.db.models import EVENT_TYPES
from app.er.pipeline import _build_ask_payload
from app.er.types import ScoredCandidate


def _ask(*people):
    payload, _ = _build_ask_payload(
        band="identity",
        passed=[
            ScoredCandidate(person_id=n, display_name=name, relation_tag=rel, hierarchy=h)
            for n, (name, rel, h) in enumerate(people, start=1)
        ],
        mention="민수",
        utterance="민수랑 저녁",
        confidence_breakdown={},
    )
    assert payload is not None
    return payload


def test_same_name_people_get_different_options():
    p = _ask(("민수", "친구", "동"), ("민수", "직장", "동"))
    assert p["options"][:2] == ["민수 (친구)", "민수 (직장)"]
    assert p["context"]["candidate_ids"] == {"민수 (친구)": 1, "민수 (직장)": 2}


def test_same_name_and_relation_are_told_apart_by_hierarchy():
    p = _ask(("민수", "직장", "상"), ("민수", "직장", "하"))
    assert p["context"]["candidate_ids"] == {"민수 (직장 · 윗사람)": 1, "민수 (직장 · 아랫사람)": 2}


def test_names_that_only_look_the_same_get_different_options():
    composed, decomposed = (unicodedata.normalize(form, "민수") for form in ("NFC", "NFD"))
    assert composed != decomposed
    p = _ask((composed, "친구", "동"), (decomposed, "직장", "동"))
    shown = [unicodedata.normalize("NFC", option) for option in p["options"][:2]]
    assert shown == ["민수 (친구)", "민수 (직장)"]
    assert list(p["context"]["candidate_ids"].values()) == [1, 2]


def test_a_person_named_like_the_reject_option_is_told_apart_from_it():
    p = _ask(("아니요, 다른 사람이에요", "친구", "동"), ("민수", "친구", "동"))
    assert p["options"] == ["아니요, 다른 사람이에요 (친구)", "민수", "아니요, 다른 사람이에요"]


def test_different_names_are_left_alone():
    p = _ask(("김민수", "친구", "동"), ("이민수", "친구", "동"))
    assert p["options"][:2] == ["김민수", "이민수"]


def test_every_event_type_has_one_shared_label():
    labels = json.loads(
        (Path(app.db.__file__).parent / "event_type_labels.json").read_text(encoding="utf-8")
    )
    assert set(labels) == set(EVENT_TYPES)
