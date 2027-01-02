"""Refs: P1-schema R8 R9 D4 D5 S3.1 F-08e812 -- app.db.models 메타데이터 검사 (DB 없이 실행).

각 테스트는 "어떤 잘못을 잡는가"를 이름에 드러낸다. `Base.metadata` 만 읽고
실제 DB 접속은 하지 않는다.
"""

from __future__ import annotations

from sqlalchemy import CheckConstraint, DateTime, Index
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.schema import CreateTable

import app.db.models as m
from app.db.base import Base

# S3.1 권위 정의 (docs/wiki/specs/S3.1-schema-v2.md) -- 이 집합과 글자 그대로 대응해야 한다.
S3_1_TABLE_COLUMNS = {
    "persons": {
        "id",
        "user_id",
        "display_name",
        "relation_tag",
        "hierarchy",
        "created_at",
        "updated_at",
    },
    "person_aliases": {
        "id",
        "person_id",
        "alias",
        "source",
        "embedding",
        "confirmed_at",
    },
    "person_facts": {
        "id",
        "person_id",
        "key",
        "value",
        "confidence",
        "updated_at",
        "sensitive_category",  # 0006 보충(CR-009)
    },
    "fact_sources": {"fact_id", "event_id"},
    "events": {
        "id",
        "person_id",
        "type",
        "content",
        "raw_utterance",
        "occurred_at",
        "created_at",
        "sensitive_category",  # 0006 보충(CR-009)
        "consent_question_id",  # 0006 보충(CR-009)
        "promoted_at",
    },
    # 0006 보충(CR-009): schedules.sensitive_category.
    "schedules": {"id", "person_id", "title", "scheduled_at", "briefed_at", "sensitive_category"},
    "pending_questions": {
        "id",
        "session_id",
        "user_id",
        "kind",
        "question",
        "options",
        "context",
        "answer",
        "created_at",
        "answered_at",
    },
    "push_subscriptions": {"id", "user_id", "endpoint", "keys", "created_at"},
    "agent_traces": {
        "id",
        "session_id",
        "step",
        "tool_name",
        "input",
        "output",
        "tokens_in",
        "tokens_out",
        "created_at",
    },
    # 보충(CR-006 · D18, S3.1 0003) — 계정과 계정별 격리.
    # 0004 보충(CR-007): users.nickname 추가. 0006 보충(CR-009): 고지 동의 판 번호·시각.
    "users": {
        "id",
        "username",
        "password_hash",
        "nickname",
        "created_at",
        "privacy_notice_version",
        "privacy_notice_accepted_at",
    },
    "auth_sessions": {"id", "user_id", "token_hash", "created_at", "expires_at"},
    "chat_messages": {"id", "user_id", "role", "content", "question_id", "turn_id", "created_at"},
    # 0005 보충(CR-008): MCP 개인 접근 토큰.
    "mcp_tokens": {"id", "user_id", "token_hash", "created_at", "expires_at", "last_used_at"},
    "jobs": {
        "id",
        "kind",
        "person_id",
        "status",
        "run_at",
        "attempt",
        "lease_until",
        "ai_calls",
        "last_error",
        "created_at",
        "finished_at",
        "schedule_id",
        "subscription_id",
        "asked",
    },
    "briefings": {
        "schedule_id",
        "version",
        "composer",
        "pattern_sentences",
        "lines",
        "suggestion",
        "generated_at",
    },
    "worker_heartbeat": {"id", "seen_at"},
    "turns": {
        "id",
        "user_id",
        "request_key",
        "kind",
        "question_id",
        "status",
        "attempt",
        "tries",
        "ai_calls",
        "lease_until",
        "result",
        "error_code",
        "received_at",
        "queued_at",
        "finished_at",
    },
}

NULLABLE_COLUMNS = {
    "embedding",
    "confirmed_at",
    "briefed_at",
    "answer",
    "answered_at",
    "question_id",
    "last_used_at",  # 0005 보충(CR-008) -- 토큰을 쓰기 전에는 값이 없다.
    # 0006 보충(CR-009) -- 이름 집합이라 `sensitive_category` 는 세 표에 있어도 한 번 센다.
    "sensitive_category",
    "consent_question_id",
    "privacy_notice_version",
    "privacy_notice_accepted_at",
    "promoted_at",
    "lease_until",
    "last_error",
    "finished_at",
    "turn_id",
    "result",
    "error_code",
    "schedule_id",
    "subscription_id",
    "suggestion",
}

JSONB_COLUMNS = {
    ("pending_questions", "options"),
    ("pending_questions", "context"),
    ("push_subscriptions", "keys"),
    ("agent_traces", "input"),
    ("agent_traces", "output"),
    ("turns", "result"),
    ("briefings", "pattern_sentences"),
    ("briefings", "lines"),
    ("briefings", "suggestion"),
}

TIMESTAMP_COLUMNS = {
    ("persons", "created_at"),
    ("persons", "updated_at"),
    ("person_aliases", "confirmed_at"),
    ("person_facts", "updated_at"),
    ("events", "occurred_at"),
    ("events", "created_at"),
    ("schedules", "scheduled_at"),
    ("schedules", "briefed_at"),
    ("pending_questions", "created_at"),
    ("pending_questions", "answered_at"),
    ("push_subscriptions", "created_at"),
    ("agent_traces", "created_at"),
    ("users", "privacy_notice_accepted_at"),  # 0006 보충(CR-009)
    ("events", "promoted_at"),
    ("jobs", "run_at"),
    ("jobs", "lease_until"),
    ("jobs", "created_at"),
    ("jobs", "finished_at"),
    ("worker_heartbeat", "seen_at"),
    ("turns", "lease_until"),
    ("turns", "received_at"),
    ("turns", "queued_at"),
    ("turns", "finished_at"),
    ("briefings", "generated_at"),
}

# FK: (table, column, referred_table, referred_column)
EXPECTED_FKS = {
    ("person_aliases", "person_id", "persons", "id"),
    ("person_facts", "person_id", "persons", "id"),
    ("events", "person_id", "persons", "id"),
    ("schedules", "person_id", "persons", "id"),
    ("fact_sources", "fact_id", "person_facts", "id"),
    ("fact_sources", "event_id", "events", "id"),
    # 보충(0003) — 새 테이블 두 곳만 users FK. 기존 user_id 컬럼에는 FK 가 없다(결정 O).
    ("auth_sessions", "user_id", "users", "id"),
    ("chat_messages", "user_id", "users", "id"),
    ("mcp_tokens", "user_id", "users", "id"),  # 0005 보충(CR-008)
    ("jobs", "person_id", "persons", "id"),
    ("jobs", "schedule_id", "schedules", "id"),
    ("jobs", "person_id", "schedules", "person_id"),
    ("jobs", "subscription_id", "push_subscriptions", "id"),
    ("briefings", "schedule_id", "schedules", "id"),
    ("turns", "user_id", "users", "id"),
    ("turns", "question_id", "pending_questions", "id"),
    ("chat_messages", "turn_id", "turns", "id"),
}


def _table(name: str):
    return Base.metadata.tables[name]


def test_table_name_set_matches_s3_1_exactly_and_person_embeddings_absent():
    names = set(Base.metadata.tables.keys())
    assert names == set(S3_1_TABLE_COLUMNS.keys())
    assert len(names) == 17
    assert "person_embeddings" not in names


def test_each_table_column_set_matches_s3_1_exactly():
    """각 테이블 컬럼 이름 집합이 S3.1 과 정확히 같다(누락·추가 모두 실패)."""
    for table_name, expected_columns in S3_1_TABLE_COLUMNS.items():
        table = _table(table_name)
        actual_columns = {c.name for c in table.columns}
        assert actual_columns == expected_columns, (
            f"{table_name}: expected={expected_columns} actual={actual_columns}"
        )


def test_total_column_count_equals_125_verified_by_literal_transcription_of_s3_1():
    total = sum(len(cols) for cols in S3_1_TABLE_COLUMNS.values())
    actual_total = sum(len(t.columns) for t in Base.metadata.tables.values())
    assert total == 125
    assert actual_total == 125


def _check_constraints(table_name: str) -> list[CheckConstraint]:
    table = _table(table_name)
    return [c for c in table.constraints if isinstance(c, CheckConstraint)]


def test_events_type_check_contains_all_seven_event_types():
    """events.type CHECK 이 EVENT_TYPES 7개 값을 모두 포함한다."""
    # 0006 보충 -- events 에는 `sensitive_category` CHECK 가 더해졌으므로 `type` CHECK 만 고른다.
    checks = [c for c in _check_constraints("events") if "type" in str(c.sqltext)]
    assert len(checks) == 1
    sql_text = str(checks[0].sqltext)
    assert len(m.EVENT_TYPES) == 7
    for value in m.EVENT_TYPES:
        assert value in sql_text


def test_persons_relation_tag_check_contains_all_five_tags():
    """persons.relation_tag CHECK 이 RELATION_TAGS 5개 값을 모두 포함한다."""
    checks = _check_constraints("persons")
    relation_check = [c for c in checks if "relation_tag" in str(c.sqltext)]
    assert len(relation_check) == 1
    sql_text = str(relation_check[0].sqltext)
    assert len(m.RELATION_TAGS) == 5
    for value in m.RELATION_TAGS:
        assert value in sql_text


def test_persons_hierarchy_check_contains_all_three_values():
    """persons.hierarchy CHECK 이 HIERARCHIES 3개 값을 모두 포함한다."""
    checks = _check_constraints("persons")
    hierarchy_check = [c for c in checks if "hierarchy" in str(c.sqltext)]
    assert len(hierarchy_check) == 1
    sql_text = str(hierarchy_check[0].sqltext)
    assert len(m.HIERARCHIES) == 3
    for value in m.HIERARCHIES:
        assert value in sql_text


def test_pending_questions_kind_check_contains_all_four_kinds():
    """pending_questions.kind CHECK 이 QUESTION_KINDS 4개 값(0006: sensitive 추가)을 모두 포함한다."""
    checks = _check_constraints("pending_questions")
    assert len(checks) == 1
    sql_text = str(checks[0].sqltext)
    assert len(m.QUESTION_KINDS) == 4
    for value in m.QUESTION_KINDS:
        assert value in sql_text


def test_exactly_eight_check_constraints_exist_total():
    """CHECK 제약이 정확히 8개다 -- 원본 5(events, persons x2, pending_questions, chat_messages)
    + 0006 보충 3(events·person_facts·schedules 의 `sensitive_category`)."""
    total = sum(
        len(_check_constraints(t))
        for t in ("events", "persons", "pending_questions", "person_aliases", "person_facts",
                   "fact_sources", "schedules", "push_subscriptions", "agent_traces",
                   "chat_messages")
    )
    assert total == 8


def test_all_foreign_keys_cascade_except_a_message_outlives_its_turn():
    found = set()
    for table in Base.metadata.tables.values():
        for fk in table.foreign_keys:
            outlives = (table.name, fk.parent.name) == ("chat_messages", "turn_id")
            expected = "SET NULL" if outlives else "CASCADE"
            assert fk.ondelete == expected, f"{table.name}.{fk.parent.name} ondelete={fk.ondelete}"
            found.add((table.name, fk.parent.name, fk.column.table.name, fk.column.name))
    assert found == EXPECTED_FKS
    assert len(found) == 17


def test_fact_sources_has_composite_primary_key_and_no_surrogate_id_column():
    """fact_sources 는 대리키 id 가 없고 PK 가 정확히 {fact_id, event_id} 다."""
    table = _table("fact_sources")
    pk_columns = {c.name for c in table.primary_key.columns}
    assert pk_columns == {"fact_id", "event_id"}
    assert "id" not in {c.name for c in table.columns}


def test_person_aliases_embedding_is_nullable_vector_of_dimension_1536():
    """person_aliases.embedding 이 Vector(1536) 이고 nullable 이다(D4 D5)."""
    table = _table("person_aliases")
    column = table.columns["embedding"]
    assert type(column.type).__name__ == "VECTOR"  # pgvector.sqlalchemy.Vector 별칭
    assert column.type.dim == 1536
    assert column.nullable is True


def test_nullable_columns_are_exactly_the_deferred_fields():
    nullable_found = set()
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if column.nullable:
                nullable_found.add(column.name)
    assert nullable_found == NULLABLE_COLUMNS


def test_not_null_columns_cover_all_tool_signature_required_arguments():
    """S3.2 필수 인자에 대응하는 컬럼들이 전부 NOT NULL 이다."""
    required_not_null = {
        ("events", "person_id"),
        ("events", "type"),
        ("events", "content"),
        ("events", "occurred_at"),
        ("events", "raw_utterance"),
        ("schedules", "person_id"),
        ("schedules", "title"),
        ("schedules", "scheduled_at"),
        ("pending_questions", "kind"),
        ("pending_questions", "question"),
        ("pending_questions", "options"),
        ("pending_questions", "context"),
    }
    for table_name, column_name in required_not_null:
        column = _table(table_name).columns[column_name]
        assert column.nullable is False, f"{table_name}.{column_name} should be NOT NULL"


def test_jsonb_columns_have_jsonb_type():
    """JSONB_COLUMNS 의 9개 컬럼이 JSONB 타입이다."""
    assert len(JSONB_COLUMNS) == 9
    for table_name, column_name in JSONB_COLUMNS:
        column = _table(table_name).columns[column_name]
        assert isinstance(column.type, JSONB)


def test_all_timestamp_columns_are_timezone_aware():
    """모든 타임스탬프 컬럼이 DateTime(timezone=True) 다."""
    for table_name, column_name in TIMESTAMP_COLUMNS:
        column = _table(table_name).columns[column_name]
        assert isinstance(column.type, DateTime)
        assert column.type.timezone is True


EXPECTED_INDEXES = {
    "persons": [("ix_persons_user_id", None)],
    "person_aliases": [
        ("ix_person_aliases_person_id", None),
        ("ix_person_aliases_alias", None),
    ],
    "events": [("ix_events_person_id_occurred_at", None), ("ix_events_person_id_unpromoted", "partial")],
    "schedules": [("ix_schedules_scheduled_at", None)],
    "pending_questions": [
        ("ix_pending_questions_session_id_created_at", None),
        ("ix_pending_questions_session_id_unanswered", "partial"),
        ("ix_pending_questions_user_id_answered_at", None),
    ],
    "auth_sessions": [("ix_auth_sessions_user_id", None)],
    "chat_messages": [("ix_chat_messages_user_id_created_at", None)],
    "person_facts": [("ix_person_facts_person_id_key", None)],
    "fact_sources": [("ix_fact_sources_event_id", None)],
    "agent_traces": [("ix_agent_traces_session_id_created_at", None)],
    "jobs": [
        ("ix_jobs_person_id", None),
        ("ix_jobs_queued", "partial"),
        ("uq_jobs_promote_queued", "partial"),
        ("uq_jobs_promote_running", "partial"),
        ("uq_jobs_briefing_open", "partial"),
        ("uq_jobs_push_queued", "partial"),
        ("ix_jobs_schedule_id", None),
        ("ix_jobs_subscription_id", None),
    ],
    "turns": [("ix_turns_open", "partial"), ("uq_turns_user_id_running", "partial")],
}


def test_all_expected_indexes_exist_with_partial_index_having_postgresql_where():
    total = 0
    for table_name, expected in EXPECTED_INDEXES.items():
        table = _table(table_name)
        index_by_name: dict[str, Index] = {ix.name: ix for ix in table.indexes}
        for index_name, kind in expected:
            assert index_name in index_by_name, f"missing index {index_name} on {table_name}"
            total += 1
            if kind == "partial":
                where_clause = index_by_name[index_name].dialect_options["postgresql"]["where"]
                assert where_clause is not None
    assert total == 24


def test_ddl_compiles_with_vector_1536_and_on_delete_cascade_in_postgresql_dialect():
    """PostgreSQL dialect 로 컴파일한 DDL 에 vector(1536) 과 ON DELETE CASCADE 가 나온다."""
    aliases_ddl = str(CreateTable(_table("person_aliases")).compile(dialect=postgresql.dialect()))
    assert "VECTOR(1536)" in aliases_ddl.upper()

    events_ddl = str(CreateTable(_table("events")).compile(dialect=postgresql.dialect()))
    assert "ON DELETE CASCADE" in events_ddl

    fact_sources_ddl = str(
        CreateTable(_table("fact_sources")).compile(dialect=postgresql.dialect())
    )
    assert fact_sources_ddl.count("ON DELETE CASCADE") == 2
