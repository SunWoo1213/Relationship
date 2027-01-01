from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from alembic import command
from sqlalchemy import create_engine, text

from tests.db_bootstrap import ensure_test_database_ready
from tests.test_migration_0003 import (
    REPO_ROOT,
    _alembic_cfg,
    _columns,
    _constraint_violated,
    _in_mig_env,
    _mig_env,
    _version,
)

pytestmark = pytest.mark.dbtest

EARLY = datetime(2026, 11, 1, tzinfo=timezone.utc)
LATE = datetime(2026, 11, 2, tzinfo=timezone.utc)
MINE, OTHERS = 7101, 7102

OLD_TRACES = [
    ("memory_promote", LATE, {"person_id": MINE, "considered_event_ids": [3, 4]}),
    ("memory_promote", EARLY, {"person_id": MINE, "considered_event_ids": [1, 2, 3]}),
    ("memory_promote", EARLY, {"person_id": MINE, "considered_event_ids": []}),
    ("memory_promote", EARLY, {"person_id": MINE, "considered_event_ids": [8, 99999]}),
    ("memory_promote", EARLY, {"person_id": MINE, "considered_event_ids": "5"}),
    ("memory_promote", EARLY, {"person_id": MINE, "considered_event_ids": ["x", None, {"a": 1}]}),
    ("memory_promote", EARLY, {"source": "direct", "person_id": MINE}),
    ("memory_promote", EARLY, None),
    ("tool_error", EARLY, {"person_id": MINE, "considered_event_ids": [6]}),
]


@pytest.fixture(scope="module")
def mig(db_engine):
    conn, overrides = _mig_env()
    engine = create_engine(conn.sqlalchemy_url())
    cfg = _alembic_cfg()
    with _in_mig_env(overrides):
        ensure_test_database_ready(conn.sqlalchemy_url(), repo_root=REPO_ROOT)
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "0006")
        with engine.begin() as c:
            c.execute(text("INSERT INTO users (id, username, nickname, password_hash) VALUES ('m7', 'm7', 'm7', 'h')"))
            for person_id in (MINE, OTHERS):
                c.execute(
                    text(
                        "INSERT INTO persons (id, user_id, display_name, relation_tag, hierarchy)"
                        " VALUES (:p, 'm7', '민수', '친구', '동')"
                    ),
                    {"p": person_id},
                )
            for event_id in range(1, 9):
                c.execute(
                    text(
                        "INSERT INTO events (id, person_id, type, content, raw_utterance, occurred_at)"
                        " VALUES (:e, :p, 'meal', '점심', '점심 먹음', now())"
                    ),
                    {"e": event_id, "p": OTHERS if event_id == 8 else MINE},
                )
            for step, at, output in OLD_TRACES:
                c.execute(
                    text(
                        "INSERT INTO agent_traces"
                        " (session_id, step, tool_name, input, output, tokens_in, tokens_out, created_at)"
                        " VALUES ('chat:m7', :s, 'memory', '{}', CAST(:o AS jsonb), 0, 0, :at)"
                    ),
                    {"s": step, "o": json.dumps(output), "at": at},
                )
        command.upgrade(cfg, "0007")
    yield {"engine": engine, "env": overrides, "cfg": cfg}
    with _in_mig_env(overrides):
        command.upgrade(cfg, "head")
    engine.dispose()


def promoted(engine):
    with engine.connect() as c:
        return dict(c.execute(text("SELECT id, promoted_at FROM events ORDER BY id")).tuples().all())


EXPECTED = {1: EARLY, 2: EARLY, 3: EARLY, 4: LATE, 5: None, 6: None, 7: None, 8: None}


def test_old_promotion_records_become_a_time_on_each_event(mig):
    assert promoted(mig["engine"]) == EXPECTED


def test_down_then_up_gives_the_same_progress(mig):
    engine = mig["engine"]
    with engine.begin() as c:
        c.execute(text("INSERT INTO jobs (kind, person_id) VALUES ('promote', :p)"), {"p": MINE})
        c.execute(text("INSERT INTO worker_heartbeat (seen_at) VALUES (now())"))
    with _in_mig_env(mig["env"]):
        command.downgrade(mig["cfg"], "0006")
        assert _version(engine) == "0006"
        assert "promoted_at" not in _columns(engine, "events")
        assert _columns(engine, "jobs") == _columns(engine, "worker_heartbeat") == set()
        command.upgrade(mig["cfg"], "0007")
    assert promoted(engine) == EXPECTED
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 0


def test_models_and_database_agree(mig):
    with _in_mig_env(mig["env"]):
        command.upgrade(mig["cfg"], "head")
        command.check(mig["cfg"])


RUNNING = "INSERT INTO jobs (kind, person_id, status, attempt, lease_until) VALUES ('promote', 7101, 'running', 1, now())"
QUEUED = "INSERT INTO jobs (kind, person_id) VALUES ('promote', 7101)"


@pytest.mark.parametrize(
    ("columns", "values", "constraint"),
    [
        ("kind", "'other'", "ck_jobs_kind_valid"),
        ("status", "'paused'", "ck_jobs_status_valid"),
        ("status", "'running'", "ck_jobs_running_has_lease"),
        ("lease_until", "now()", "ck_jobs_running_has_lease"),
        ("status", "'done'", "ck_jobs_finished_has_time"),
        ("finished_at", "now()", "ck_jobs_finished_has_time"),
        ("status, finished_at", "'dead', now()", "ck_jobs_dead_has_error"),
    ],
)
def test_the_table_refuses_a_job_that_cannot_exist(mig, columns, values, constraint):
    given = {"kind": "'promote'", "person_id": "7101", **dict(zip(columns.split(", "), values.split(", "), strict=True))}
    error = _constraint_violated(
        mig["engine"], f"INSERT INTO jobs ({', '.join(given)}) VALUES ({', '.join(given.values())})"
    )
    assert error.orig.diag.constraint_name == constraint


@pytest.mark.parametrize(
    ("row", "constraint"), [(QUEUED, "uq_jobs_promote_queued"), (RUNNING, "uq_jobs_promote_running")]
)
def test_one_person_has_one_waiting_and_one_running_job(mig, row, constraint):
    other = RUNNING if row is QUEUED else QUEUED
    error = _constraint_violated(mig["engine"], row, setup=(other, row))
    assert error.orig.diag.constraint_name == constraint


def test_the_heartbeat_is_a_single_row(mig):
    beat = "INSERT INTO worker_heartbeat (id, seen_at) VALUES ({}, now())"
    assert _constraint_violated(mig["engine"], beat.format(2)).orig.diag.constraint_name == "ck_worker_heartbeat_single_row"
    assert _constraint_violated(mig["engine"], beat.format(1), setup=(beat.format(1),)).orig.diag.constraint_name == (
        "pk_worker_heartbeat"
    )
