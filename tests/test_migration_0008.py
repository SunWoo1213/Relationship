from __future__ import annotations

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

ACCOUNT = "INSERT INTO users (id, username, nickname, password_hash) VALUES ('m8', 'm8', 'm8', 'h')"
OLD_CHAT = "INSERT INTO chat_messages (user_id, role, content) VALUES ('m8', 'user', '옛 말'), ('m8', 'assistant', '옛 답')"
QUESTION = (
    "INSERT INTO pending_questions (id, session_id, user_id, kind, question, options, context)"
    " VALUES (81, 'chat:m8', 'm8', 'schedule', '언제?', '[\"내일\"]', '{}')"
)


def turn(**given):
    row = {"user_id": "'m8'", "request_key": "gen_random_uuid()", "kind": "'chat'", "received_at": "now()", **given}
    return f"INSERT INTO turns ({', '.join(row)}) VALUES ({', '.join(row.values())})"


RUNNING = {"status": "'running'", "attempt": "1", "lease_until": "now()"}
DONE = {"status": "'done'", "result": "'{}'", "finished_at": "now()"}
FAILED = {"status": "'failed'", "error_code": "'busy'", "finished_at": "now()"}


@pytest.fixture(scope="module")
def mig(db_engine):
    conn, overrides = _mig_env()
    engine = create_engine(conn.sqlalchemy_url())
    cfg = _alembic_cfg()
    with _in_mig_env(overrides):
        ensure_test_database_ready(conn.sqlalchemy_url(), repo_root=REPO_ROOT)
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "0007")
        with engine.begin() as c:
            for row in (ACCOUNT, OLD_CHAT, QUESTION):
                c.execute(text(row))
        command.upgrade(cfg, "0008")
    yield {"engine": engine, "env": overrides, "cfg": cfg}
    with engine.begin() as c:
        c.execute(text("DELETE FROM turns"))
    with _in_mig_env(overrides):
        command.upgrade(cfg, "head")
    engine.dispose()


def select(engine, sql):
    with engine.connect() as c:
        return [tuple(row) for row in c.execute(text(sql))]


def test_old_messages_belong_to_no_turn(mig):
    assert select(mig["engine"], "SELECT content, turn_id FROM chat_messages ORDER BY id") == [
        ("옛 말", None),
        ("옛 답", None),
    ]


def test_models_and_database_agree(mig):
    with _in_mig_env(mig["env"]):
        command.upgrade(mig["cfg"], "head")
        command.check(mig["cfg"])
        command.downgrade(mig["cfg"], "0008")


@pytest.mark.parametrize(
    ("given", "constraint"),
    [
        ({"kind": "'other'"}, "ck_turns_kind_valid"),
        ({"status": "'paused'"}, "ck_turns_status_valid"),
        ({"kind": "'answer'"}, "ck_turns_answer_has_question"),
        ({"question_id": "81"}, "ck_turns_answer_has_question"),
        ({"status": "'running'"}, "ck_turns_running_has_lease"),
        ({"lease_until": "now()"}, "ck_turns_running_has_lease"),
        ({**DONE, "result": "NULL"}, "ck_turns_done_has_result"),
        ({"result": "'{}'"}, "ck_turns_done_has_result"),
        ({**DONE, "result": "'null'"}, "ck_turns_result_is_object"),
        ({**DONE, "result": "'[]'"}, "ck_turns_result_is_object"),
        ({**FAILED, "error_code": "NULL"}, "ck_turns_failed_has_error"),
        ({"error_code": "'busy'"}, "ck_turns_failed_has_error"),
        ({**FAILED, "error_code": "'oops'"}, "ck_turns_error_code_valid"),
        ({**DONE, "finished_at": "NULL"}, "ck_turns_finished_has_time"),
        ({**FAILED, "finished_at": "NULL"}, "ck_turns_finished_has_time"),
        ({"finished_at": "now()"}, "ck_turns_finished_has_time"),
        ({"user_id": "'nobody'"}, "fk_turns_user_id_users"),
        ({"kind": "'answer'", "question_id": "82"}, "fk_turns_question_id_pending_questions"),
    ],
)
def test_the_table_refuses_a_turn_that_cannot_exist(mig, given, constraint):
    assert _constraint_violated(mig["engine"], turn(**given)).orig.diag.constraint_name == constraint


@pytest.mark.parametrize("given", [{}, RUNNING, DONE, FAILED, {"kind": "'answer'", "question_id": "81"}])
def test_the_table_takes_each_turn_that_can_exist(mig, given):
    with mig["engine"].connect() as c:
        c.execute(text(turn(**given)))
        c.rollback()


@pytest.mark.parametrize(
    ("given", "constraint"),
    [
        ({"request_key": "'11111111-1111-4111-8111-111111111111'"}, "uq_turns_user_id_request_key"),
        ({"kind": "'answer'", "question_id": "81"}, "uq_turns_question_id"),
        (RUNNING, "uq_turns_user_id_running"),
    ],
)
def test_a_second_turn_of_the_same_kind_is_refused(mig, given, constraint):
    error = _constraint_violated(mig["engine"], turn(**given), setup=(turn(**given),))
    assert error.orig.diag.constraint_name == constraint


def test_a_turn_has_one_reply_and_its_messages_outlive_it(mig):
    reply = "INSERT INTO chat_messages (user_id, role, content, turn_id) VALUES ('m8', 'assistant', '답', 801)"
    first = (turn(id="801", **DONE), reply)
    error = _constraint_violated(mig["engine"], reply, setup=first)
    assert error.orig.diag.constraint_name == "uq_chat_messages_turn_id_role"
    with mig["engine"].connect() as c:
        for row in (*first, "DELETE FROM turns WHERE id = 801"):
            c.execute(text(row))
        assert c.execute(text("SELECT turn_id FROM chat_messages WHERE content = '답'")).scalar_one() is None
        c.rollback()


def test_going_down_is_refused_while_a_message_is_waiting_or_failed(mig):
    engine = mig["engine"]
    with engine.begin() as c:
        for given in (DONE, FAILED, FAILED, {}):
            c.execute(text(turn(**given)))
    with _in_mig_env(mig["env"]), pytest.raises(RuntimeError, match="0008 downgrade") as refused:
        command.downgrade(mig["cfg"], "0007")
    assert "failed 2" in str(refused.value)
    assert "queued 1" in str(refused.value)
    assert _version(engine) == "0008"
    assert select(engine, "SELECT status, count(*) FROM turns GROUP BY 1 ORDER BY 1") == [
        ("done", 1),
        ("failed", 2),
        ("queued", 1),
    ]


def test_going_down_and_up_keeps_every_message(mig):
    engine = mig["engine"]
    with engine.begin() as c:
        c.execute(text("DELETE FROM turns"))
        c.execute(text(turn(id="802", **DONE)))
        c.execute(text("UPDATE chat_messages SET turn_id = 802"))
    with _in_mig_env(mig["env"]):
        command.downgrade(mig["cfg"], "0007")
        assert _version(engine) == "0007"
        assert _columns(engine, "turns") == set()
        assert "turn_id" not in _columns(engine, "chat_messages")
        command.upgrade(mig["cfg"], "0008")
    assert select(engine, "SELECT content, turn_id FROM chat_messages ORDER BY id") == [("옛 말", None), ("옛 답", None)]
