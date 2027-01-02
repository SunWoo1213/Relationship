"""briefings, jobs 에 브리핑과 푸시

Revision ID: 0009
Revises: 0008
Create Date: 2027-01-02 17:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RECORDED = """
    SELECT DISTINCT ON (s.id)
        s.id AS schedule_id,
        count(*) OVER (PARTITION BY s.id) AS version,
        t.output ->> 'composer' AS composer,
        CASE jsonb_typeof(t.output -> 'pattern_sentences')
            WHEN 'array' THEN t.output -> 'pattern_sentences' ELSE '[]' END AS pattern_sentences,
        CASE jsonb_typeof(t.output -> 'lines') WHEN 'array' THEN t.output -> 'lines' ELSE '[]' END AS lines,
        CASE jsonb_typeof(t.output -> 'suggestion') WHEN 'object' THEN t.output -> 'suggestion' END AS suggestion,
        t.created_at AS generated_at
    FROM agent_traces t
    JOIN schedules s ON s.id::text = t.output ->> 'schedule_id' AND s.person_id::text = t.output ->> 'person_id'
    WHERE t.tool_name = 'briefing' AND t.step = 'briefing_compose' AND t.output ->> 'composer' IN ('llm', 'template')
    ORDER BY s.id, t.created_at DESC, t.id DESC
"""
CONTENT = "schedule_id, composer, pattern_sentences, lines, suggestion, generated_at"


def one_promotion_per_person(where: str) -> None:
    for status in ("queued", "running"):
        op.drop_index(f"uq_jobs_promote_{status}", "jobs")
        op.create_index(
            f"uq_jobs_promote_{status}",
            "jobs",
            ["person_id"],
            unique=True,
            postgresql_where=sa.text(f"{where}status = '{status}'"),
        )


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("ANALYZE agent_traces, schedules")
    op.create_unique_constraint(op.f("uq_schedules_id_person_id"), "schedules", ["id", "person_id"])
    op.create_table(
        "briefings",
        sa.Column("schedule_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("composer", sa.Text(), nullable=False),
        sa.Column("pattern_sentences", postgresql.JSONB(), nullable=False),
        sa.Column("lines", postgresql.JSONB(), nullable=False),
        sa.Column("suggestion", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version >= 1", name=op.f("ck_briefings_version_positive")),
        sa.CheckConstraint("composer IN ('llm', 'template')", name=op.f("ck_briefings_composer_valid")),
        sa.CheckConstraint(
            "jsonb_typeof(pattern_sentences) = 'array'", name=op.f("ck_briefings_pattern_sentences_is_array")
        ),
        sa.CheckConstraint("jsonb_typeof(lines) = 'array'", name=op.f("ck_briefings_lines_is_array")),
        sa.CheckConstraint(
            "suggestion IS NULL OR jsonb_typeof(suggestion) = 'object'", name=op.f("ck_briefings_suggestion_is_object")
        ),
        sa.ForeignKeyConstraint(
            ["schedule_id"], ["schedules.id"], name=op.f("fk_briefings_schedule_id_schedules"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("schedule_id", name=op.f("pk_briefings")),
    )
    op.execute(f"INSERT INTO briefings (version, {CONTENT}) SELECT version, {CONTENT} FROM ({RECORDED}) recorded")

    op.add_column("jobs", sa.Column("schedule_id", sa.BigInteger(), nullable=True))
    op.add_column("jobs", sa.Column("subscription_id", sa.BigInteger(), nullable=True))
    op.add_column("jobs", sa.Column("asked", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.drop_constraint(op.f("ck_jobs_kind_valid"), "jobs", type_="check")
    op.create_check_constraint(op.f("ck_jobs_kind_valid"), "jobs", "kind IN ('promote', 'briefing', 'push')")
    op.create_check_constraint(
        op.f("ck_jobs_target_fits_kind"),
        "jobs",
        "(kind = 'promote') = (schedule_id IS NULL) AND (kind = 'push') = (subscription_id IS NOT NULL)",
    )
    op.create_check_constraint(op.f("ck_jobs_only_briefing_is_asked"), "jobs", "NOT asked OR kind = 'briefing'")
    op.create_foreign_key(
        op.f("fk_jobs_schedule_id_person_id_schedules"),
        "jobs",
        "schedules",
        ["schedule_id", "person_id"],
        ["id", "person_id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f("fk_jobs_subscription_id_push_subscriptions"),
        "jobs",
        "push_subscriptions",
        ["subscription_id"],
        ["id"],
        ondelete="CASCADE",
    )
    one_promotion_per_person("kind = 'promote' AND ")
    op.create_index(
        "uq_jobs_briefing_open",
        "jobs",
        ["schedule_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'briefing' AND status <> 'done'"),
    )
    op.create_index(
        "uq_jobs_push_queued",
        "jobs",
        ["schedule_id", "subscription_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'push' AND status = 'queued'"),
    )
    op.create_index("ix_jobs_schedule_id", "jobs", ["schedule_id"])
    op.create_index("ix_jobs_subscription_id", "jobs", ["subscription_id"])


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("LOCK TABLE briefings, jobs IN ACCESS EXCLUSIVE MODE")
    lost_briefings, lost_jobs = (
        op.get_bind()
        .execute(
            sa.text(
                f"SELECT (SELECT count(*) FROM (SELECT {CONTENT} FROM briefings"
                f" EXCEPT SELECT {CONTENT} FROM ({RECORDED}) recorded) missing),"
                " (SELECT count(*) FROM jobs WHERE status IN ('queued', 'running') AND (asked OR kind = 'push'))"
            )
        )
        .one()
    )
    if lost_briefings or lost_jobs:
        raise RuntimeError(
            "0009 downgrade 거부 -- 잃을 것이 있다(아무것도 지우지 않았다):"
            f" 기록에 없는 브리핑 {lost_briefings}건 · 끝나지 않은 부탁과 알림 {lost_jobs}건"
        )
    op.execute("DELETE FROM jobs WHERE kind <> 'promote'")
    one_promotion_per_person("")
    op.drop_constraint(op.f("ck_jobs_kind_valid"), "jobs", type_="check")
    op.create_check_constraint(op.f("ck_jobs_kind_valid"), "jobs", "kind IN ('promote')")
    for column in ("asked", "subscription_id", "schedule_id"):
        op.drop_column("jobs", column)
    op.drop_table("briefings")
    op.drop_constraint(op.f("uq_schedules_id_person_id"), "schedules", type_="unique")
