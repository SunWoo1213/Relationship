from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text

from app.db.session import session_scope
from app.jobs import store
from app.memory.extract import _parse_extraction
from app.settings import PRIVACY_NOTICE_VERSION

NOW = datetime(2026, 1, 10, tzinfo=timezone.utc)


def rows(sql: str, **args: Any) -> list[tuple[Any, ...]]:
    with session_scope() as session:
        result = session.execute(text(sql), args)
        return [tuple(row) for row in result.all()] if result.returns_rows else []


def create_account(user_id: str, notice_version: int | None = PRIVACY_NOTICE_VERSION) -> None:
    rows(
        "INSERT INTO users (id, username, nickname, password_hash, privacy_notice_version)"
        " VALUES (:u, :u, :u, '!', :v)",
        u=user_id,
        v=notice_version,
    )


def create_person(user_id: str) -> int:
    return rows(
        "INSERT INTO persons (user_id, display_name, relation_tag, hierarchy)"
        " VALUES (:u, '민수', '친구', '동') RETURNING id",
        u=user_id,
    )[0][0]


def delete_account(user_id: str) -> None:
    rows(
        "DELETE FROM agent_traces WHERE session_id IN"
        " (SELECT 'job:' || j.id FROM jobs j JOIN persons p ON p.id = j.person_id WHERE p.user_id = :u)",
        u=user_id,
    )
    rows("DELETE FROM persons WHERE user_id = :u", u=user_id)
    rows("DELETE FROM users WHERE id = :u", u=user_id)


def add_events(person_id: int, count: int) -> None:
    with session_scope() as session:
        for day in range(count):
            session.execute(
                text(
                    "INSERT INTO events (person_id, type, content, raw_utterance, occurred_at)"
                    " VALUES (:p, 'meal', '밥', '밥', :t)"
                ),
                {"p": person_id, "t": NOW - timedelta(days=day)},
            )
        store.add_promotion(session, person_id)


def claim() -> store.ClaimedJob | None:
    with session_scope() as session:
        return store.claim(session)


def claimed() -> store.ClaimedJob:
    job = claim()
    assert job is not None
    return job


@contextmanager
def promotion_job() -> Iterator[store.ClaimedJob]:
    rows("DELETE FROM jobs")
    user_id = f"job-{uuid.uuid4().hex[:12]}"
    create_account(user_id)
    try:
        add_events(create_person(user_id), 5)
        yield claimed()
    finally:
        delete_account(user_id)


class JobTitleExtractor:
    def __init__(self, during: Callable[[], Any] = lambda: None) -> None:
        self.calls = 0
        self.during = during

    def extract(self, person, existing_facts, events):
        self.calls += 1
        self.during()
        known = [fact.value for fact in existing_facts if fact.key == "job"]
        return _parse_extraction(
            {
                "facts": [
                    {
                        "key": "job",
                        "value": "·".join([*known, "회사원"]),
                        "confidence": 0.9,
                        "source_event_ids": [events[0].id],
                    }
                ]
            }
        )
