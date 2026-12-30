from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from unicodedata import normalize

from sqlalchemy import select

from app.db.models import Event, Person
from app.er.types import ScoredCandidate
from app.settings import user_timezone
from app.tools.context import ToolContext

EVENT_TYPE_LABELS: dict[str, str] = json.loads(
    (Path(__file__).parents[1] / "db/event_type_labels.json").read_text(encoding="utf-8")
)
_HIERARCHY_LABELS = {"상": "윗사람", "동": "같은 급", "하": "아랫사람"}


@dataclass(frozen=True)
class NameClue:
    saved_nth: int
    last_event: str | None


def _as_seen(text: str) -> str:
    return normalize("NFC", text)


def name_clues(ctx: ToolContext, candidates: Sequence[ScoredCandidate]) -> dict[int, NameClue]:
    counts = Counter(_as_seen(c.display_name) for c in candidates)
    shared = {name for name, count in counts.items() if count > 1}
    if not shared:
        return {}

    saved: Counter[str] = Counter()
    saved_nth: dict[int, int] = {}
    people = select(Person.id, Person.display_name).where(Person.user_id == ctx.user_id)
    for person_id, display_name in ctx.session.execute(people.order_by(Person.id)):
        name = _as_seen(display_name)
        saved[name] += 1
        if name in shared:
            saved_nth[person_id] = saved[name]

    last_events = _last_events(ctx, saved_nth)
    return {pid: NameClue(nth, last_events.get(pid)) for pid, nth in saved_nth.items()}


def _last_events(ctx: ToolContext, person_ids: Mapping[int, int]) -> dict[int, str]:
    zone = user_timezone()
    this_year = ctx.now().astimezone(zone).year
    rows = ctx.session.execute(
        select(Event.person_id, Event.occurred_at, Event.type)
        .distinct(Event.person_id)
        .where(Event.person_id.in_(person_ids))
        .where(Event.sensitive_category.is_(None))
        .order_by(Event.person_id, Event.occurred_at.desc(), Event.id.desc())
    )
    hints = {}
    for person_id, occurred_at, event_type in rows:
        when = occurred_at.astimezone(zone)
        year = "" if when.year == this_year else f"{when.year}년 "
        hints[person_id] = f"{year}{when.month}월 {when.day}일 {EVENT_TYPE_LABELS[event_type]}"
    return hints


def _forms(candidate: ScoredCandidate, clue: NameClue | None) -> list[str]:
    relation = candidate.relation_tag
    details = [[relation], [relation, _HIERARCHY_LABELS.get(candidate.hierarchy or "")]]
    if clue is not None:
        nth = f"{clue.saved_nth}번째로 저장"
        details += [[relation, clue.last_event or nth], [relation, clue.last_event, nth]]
    return [candidate.display_name] + [
        f"{candidate.display_name} ({' · '.join(filter(None, parts))})" for parts in details
    ]


def distinct_labels(
    candidates: Sequence[ScoredCandidate],
    clues: Mapping[int, NameClue],
    *,
    reserved: str,
) -> list[str]:
    forms = [_forms(c, clues.get(c.person_id)) for c in candidates]
    level = [0] * len(forms)
    while True:
        labels = [form[n] for form, n in zip(forms, level, strict=True)]
        counts = Counter(_as_seen(label) for label in [*labels, reserved])
        clashing = [
            i
            for i, label in enumerate(labels)
            if counts[_as_seen(label)] > 1 and level[i] < len(forms[i]) - 1
        ]
        if not clashing:
            return labels
        for i in clashing:
            level[i] += 1
