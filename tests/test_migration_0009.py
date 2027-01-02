from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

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

NOON = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
LATER = NOON + timedelta(hours=1)
MINE, OTHERS = 9101, 9102
TWICE, TIED, BROKEN, UNTOUCHED, THEIRS = 1, 2, 3, 4, 5
PHONE = 91


def line(words):
    return {"text": words, "basis": {"fact_keys": ["hobby"], "event_ids": [1]}}


def made(schedule_id, words, person_id=MINE, **changes):
    return {
        "schedule_id": schedule_id,
        "person_id": person_id,
        "composer": "llm",
        "pattern_sentences": [{"key": "pattern:meal", "sentence": "자주 먹어요"}],
        "lines": [line(words)],
        "suggestion": line("물어보세요"),
        "push": "sent",
        **changes,
    }


OLD_TRACES = [
    ("briefing", "briefing_compose", LATER, made(TWICE, "새 글", composer="template", suggestion=None)),
    ("briefing", "briefing_compose", NOON, made(TWICE, "옛 글")),
    ("briefing", "briefing_compose", NOON, made(TIED, "먼저")),
    ("briefing", "briefing_compose", NOON, made(TIED, "나중")),
    ("briefing", "briefing_compose", NOON, made(BROKEN, "", pattern_sentences=None, lines="글", suggestion=[1])),
    ("briefing", "briefing_compose", LATER, made(UNTOUCHED, "남의 사람", person_id=OTHERS)),
    ("briefing", "briefing_compose", LATER, made(THEIRS, "남의 일정")),
    ("briefing", "briefing_compose", LATER, made(99999, "없는 일정")),
    ("briefing", "briefing_compose", LATER, made("x", "글자 번호")),
    ("briefing", "briefing_compose", LATER, made(UNTOUCHED, "모르는 것이 씀", composer="??")),
    ("briefing", "briefing_compose", LATER, []),
    ("briefing", "briefing_error", LATER, made(UNTOUCHED, "실패")),
    ("other", "briefing_compose", LATER, made(UNTOUCHED, "다른 도구")),
]

SHOWN = [
    (TWICE, 2, "template", [{"key": "pattern:meal", "sentence": "자주 먹어요"}], [line("새 글")], None, LATER),
    (TIED, 2, "llm", [{"key": "pattern:meal", "sentence": "자주 먹어요"}], [line("나중")], line("물어보세요"), NOON),
    (BROKEN, 1, "llm", [], [], None, NOON),
]
PROMOTIONS = [("promote", MINE, "queued"), ("promote", MINE, "running")]


@pytest.fixture(scope="module")
def mig(db_engine):
    conn, overrides = _mig_env()
    engine = create_engine(conn.sqlalchemy_url())
    cfg = _alembic_cfg()
    with _in_mig_env(overrides):
        ensure_test_database_ready(conn.sqlalchemy_url(), repo_root=REPO_ROOT)
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "0008")
        with engine.begin() as c:
            c.execute(text("INSERT INTO users (id, username, nickname, password_hash) VALUES ('m9', 'm9', 'm9', 'h')"))
            for person_id in (MINE, OTHERS):
                c.execute(
                    text(
                        "INSERT INTO persons (id, user_id, display_name, relation_tag, hierarchy)"
                        " VALUES (:p, 'm9', '민수', '친구', '동')"
                    ),
                    {"p": person_id},
                )
            for schedule_id in (TWICE, TIED, BROKEN, UNTOUCHED, THEIRS):
                c.execute(
                    text("INSERT INTO schedules (id, person_id, title, scheduled_at) VALUES (:s, :p, '점심', now())"),
                    {"s": schedule_id, "p": OTHERS if schedule_id == THEIRS else MINE},
                )
            for tool, step, at, output in OLD_TRACES:
                c.execute(
                    text(
                        "INSERT INTO agent_traces"
                        " (session_id, step, tool_name, input, output, tokens_in, tokens_out, created_at)"
                        " VALUES ('briefing:m9', :s, :t, '{}', CAST(:o AS jsonb), 0, 0, :at)"
                    ),
                    {"s": step, "t": tool, "o": json.dumps(output), "at": at},
                )
            c.execute(text(f"INSERT INTO jobs (kind, person_id) VALUES ('promote', {MINE})"))
            c.execute(
                text(
                    "INSERT INTO jobs (kind, person_id, status, attempt, lease_until)"
                    f" VALUES ('promote', {MINE}, 'running', 1, now())"
                )
            )
            c.execute(
                text(f"INSERT INTO push_subscriptions (id, user_id, endpoint, keys) VALUES ({PHONE}, 'm9', 'e', '{{}}')")
            )
        command.upgrade(cfg, "0009")
    yield {"engine": engine, "env": overrides, "cfg": cfg}
    with engine.begin() as c:
        c.execute(text("DELETE FROM briefings"))
        c.execute(text("DELETE FROM jobs"))
    with _in_mig_env(overrides):
        command.upgrade(cfg, "head")
    engine.dispose()


def select(engine, sql):
    with engine.connect() as c:
        return [tuple(row) for row in c.execute(text(sql))]


def briefings(engine):
    return select(
        engine,
        "SELECT schedule_id, version, composer, pattern_sentences, lines, suggestion, generated_at"
        " FROM briefings ORDER BY schedule_id",
    )


def jobs(engine):
    return select(engine, "SELECT kind, person_id, status FROM jobs ORDER BY kind, person_id, status")


def job(**given):
    row = {"kind": "'briefing'", "person_id": str(MINE), "schedule_id": str(TWICE), **given}
    return f"INSERT INTO jobs ({', '.join(row)}) VALUES ({', '.join(row.values())})"


def briefing(**given):
    row = {
        "schedule_id": str(UNTOUCHED),
        "composer": "'llm'",
        "pattern_sentences": "'[]'",
        "lines": "'[]'",
        "generated_at": "now()",
        **given,
    }
    return f"INSERT INTO briefings ({', '.join(row)}) VALUES ({', '.join(row.values())})"


PUSH = {"kind": "'push'", "subscription_id": str(PHONE)}
RUNNING = {"status": "'running'", "lease_until": "now()"}
DONE = {"status": "'done'", "finished_at": "now()"}
DEAD = {"status": "'dead'", "finished_at": "now()", "last_error": "'x'"}


def test_each_schedule_gets_its_newest_old_briefing_and_bad_records_are_left_behind(mig):
    assert briefings(mig["engine"]) == SHOWN
    assert jobs(mig["engine"]) == PROMOTIONS


def test_going_up_measures_the_old_tables_before_it_reads_them(mig):
    assert select(mig["engine"], "SELECT reltuples::int FROM pg_class WHERE oid = 'agent_traces'::regclass") == [
        (len(OLD_TRACES),)
    ]


def test_going_down_and_up_gives_the_same_briefings_and_promotions(mig):
    engine = mig["engine"]
    with _in_mig_env(mig["env"]):
        command.downgrade(mig["cfg"], "0008")
        assert _version(engine) == "0008"
        assert _columns(engine, "briefings") == set()
        assert {"schedule_id", "subscription_id", "asked"}.isdisjoint(_columns(engine, "jobs"))
        assert jobs(engine) == PROMOTIONS
        command.upgrade(mig["cfg"], "0009")
    assert briefings(engine) == SHOWN
    assert jobs(engine) == PROMOTIONS


def test_models_and_database_agree(mig):
    with _in_mig_env(mig["env"]):
        command.upgrade(mig["cfg"], "head")
        command.check(mig["cfg"])


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (job(kind="'other'"), "ck_jobs_kind_valid"),
        (job(schedule_id="NULL"), "ck_jobs_target_fits_kind"),
        (job(kind="'promote'"), "ck_jobs_target_fits_kind"),
        (job(kind="'push'"), "ck_jobs_target_fits_kind"),
        (job(subscription_id=str(PHONE)), "ck_jobs_target_fits_kind"),
        (job(person_id=str(OTHERS)), "fk_jobs_schedule_id_person_id_schedules"),
        (job(**{**PUSH, "subscription_id": "92"}), "fk_jobs_subscription_id_push_subscriptions"),
        (job(kind="'promote'", person_id=str(OTHERS), schedule_id="NULL", asked="true"), "ck_jobs_only_briefing_is_asked"),
        (job(**PUSH, asked="true"), "ck_jobs_only_briefing_is_asked"),
        (briefing(schedule_id=str(TWICE)), "pk_briefings"),
        (briefing(schedule_id="99999"), "fk_briefings_schedule_id_schedules"),
        (briefing(version="0"), "ck_briefings_version_positive"),
        (briefing(composer="'someone'"), "ck_briefings_composer_valid"),
        (briefing(pattern_sentences="'null'"), "ck_briefings_pattern_sentences_is_array"),
        (briefing(lines="'{}'"), "ck_briefings_lines_is_array"),
        (briefing(suggestion="'null'"), "ck_briefings_suggestion_is_object"),
    ],
)
def test_the_tables_refuse_what_cannot_exist(mig, row, constraint):
    assert _constraint_violated(mig["engine"], row).orig.diag.constraint_name == constraint


@pytest.mark.parametrize(
    "row", [job(), job(asked="true"), job(**PUSH), briefing(), briefing(suggestion="'{}'", version="7")]
)
def test_the_tables_take_what_can_exist_even_while_a_promotion_waits(mig, row):
    with mig["engine"].connect() as c:
        c.execute(text(row))
        c.rollback()


@pytest.mark.parametrize("first", [{}, RUNNING, DEAD])
def test_a_schedule_has_one_briefing_job_that_is_not_done(mig, first):
    error = _constraint_violated(mig["engine"], job(), setup=(job(**first),))
    assert error.orig.diag.constraint_name == "uq_jobs_briefing_open"


def test_one_push_waits_for_each_schedule_and_device(mig):
    error = _constraint_violated(mig["engine"], job(**PUSH), setup=(job(**PUSH),))
    assert error.orig.diag.constraint_name == "uq_jobs_push_queued"


def test_a_briefing_can_be_made_again_and_a_push_can_wait_behind_a_running_one(mig):
    with mig["engine"].connect() as c:
        for row in (job(**DONE), job(), job(**PUSH, **RUNNING), job(**PUSH)):
            c.execute(text(row))
        c.rollback()


@pytest.mark.parametrize(
    ("gone", "left"),
    [
        (f"DELETE FROM push_subscriptions WHERE id = {PHONE}", ["briefing"]),
        (f"DELETE FROM schedules WHERE id = {TWICE}", []),
        (f"DELETE FROM persons WHERE id = {MINE}", []),
    ],
)
def test_a_job_goes_away_with_what_it_is_for(mig, gone, left):
    with mig["engine"].connect() as c:
        for row in (job(), job(**PUSH), gone):
            c.execute(text(row))
        kinds = c.execute(text("SELECT kind FROM jobs WHERE kind <> 'promote'")).scalars().all()
        shown = c.execute(text(f"SELECT count(*) FROM briefings WHERE schedule_id = {TWICE}")).scalar_one()
        c.rollback()
    assert kinds == left
    assert shown == len(left)


@pytest.mark.parametrize(
    ("row", "told"),
    [
        (briefing(lines="'[{\"text\": \"기록에 없는 글\"}]'"), "브리핑 1건 · 끝나지 않은 부탁과 알림 0건"),
        (job(asked="true"), "브리핑 0건 · 끝나지 않은 부탁과 알림 1건"),
        (job(**PUSH, **RUNNING), "브리핑 0건 · 끝나지 않은 부탁과 알림 1건"),
    ],
)
def test_going_down_is_refused_when_something_would_be_lost(mig, row, told):
    engine = mig["engine"]
    with engine.begin() as c:
        c.execute(text(row))
    before = (briefings(engine), jobs(engine))
    with _in_mig_env(mig["env"]), pytest.raises(RuntimeError, match="0009 downgrade") as refused:
        command.downgrade(mig["cfg"], "0008")
    assert told in str(refused.value)
    assert _version(engine) == "0009"
    assert (briefings(engine), jobs(engine)) == before
    with engine.begin() as c:
        c.execute(text(f"DELETE FROM briefings WHERE schedule_id = {UNTOUCHED}"))
        c.execute(text("DELETE FROM jobs WHERE kind <> 'promote'"))


def test_going_down_drops_a_briefing_job_nobody_asked_for(mig):
    engine = mig["engine"]
    with engine.begin() as c:
        c.execute(text(job()))
    with _in_mig_env(mig["env"]):
        command.downgrade(mig["cfg"], "0008")
        assert jobs(engine) == PROMOTIONS
        command.upgrade(mig["cfg"], "0009")
    assert jobs(engine) == PROMOTIONS


def test_going_up_gives_up_while_a_schedule_is_held_and_works_once_it_is_free(mig):
    engine = mig["engine"]
    with _in_mig_env(mig["env"]):
        command.downgrade(mig["cfg"], "0008")
        with engine.connect() as holder:
            holder.execute(text(f"SELECT 1 FROM schedules WHERE id = {TWICE} FOR UPDATE"))
            started = time.monotonic()
            with pytest.raises(OperationalError, match="lock timeout"):
                command.upgrade(mig["cfg"], "0009")
            assert time.monotonic() - started < 10
            holder.rollback()
        assert _version(engine) == "0008"
        command.upgrade(mig["cfg"], "0009")
    assert briefings(engine) == SHOWN
