"""turns, chat_messages.turn_id

Revision ID: 0008
Revises: 0007
Create Date: 2027-01-01 20:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TIMESTAMP = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "turns",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("request_key", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("question_id", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.Text(), server_default="queued", nullable=False),
        sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
        sa.Column("tries", sa.Integer(), server_default="0", nullable=False),
        sa.Column("ai_calls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lease_until", TIMESTAMP, nullable=True),
        sa.Column("result", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("received_at", TIMESTAMP, nullable=False),
        sa.Column("queued_at", TIMESTAMP, server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", TIMESTAMP, nullable=True),
        sa.CheckConstraint("kind IN ('chat', 'answer')", name=op.f("ck_turns_kind_valid")),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'done', 'failed')", name=op.f("ck_turns_status_valid")
        ),
        sa.CheckConstraint(
            "(kind = 'answer') = (question_id IS NOT NULL)", name=op.f("ck_turns_answer_has_question")
        ),
        sa.CheckConstraint(
            "(status = 'running') = (lease_until IS NOT NULL)", name=op.f("ck_turns_running_has_lease")
        ),
        sa.CheckConstraint("(status = 'done') = (result IS NOT NULL)", name=op.f("ck_turns_done_has_result")),
        sa.CheckConstraint(
            "result IS NULL OR jsonb_typeof(result) = 'object'", name=op.f("ck_turns_result_is_object")
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)", name=op.f("ck_turns_failed_has_error")
        ),
        sa.CheckConstraint(
            "error_code IN ('ai_unavailable', 'turn_failed', 'busy', 'internal_error', 'gave_up')",
            name=op.f("ck_turns_error_code_valid"),
        ),
        sa.CheckConstraint(
            "(status IN ('done', 'failed')) = (finished_at IS NOT NULL)", name=op.f("ck_turns_finished_has_time")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_turns_user_id_users"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["pending_questions.id"],
            name=op.f("fk_turns_question_id_pending_questions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_turns")),
        sa.UniqueConstraint("user_id", "request_key", name=op.f("uq_turns_user_id_request_key")),
        sa.UniqueConstraint("question_id", name=op.f("uq_turns_question_id")),
    )
    op.create_index(
        "ix_turns_open",
        "turns",
        ["user_id", "id"],
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_index(
        "uq_turns_user_id_running",
        "turns",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.add_column("chat_messages", sa.Column("turn_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_chat_messages_turn_id_turns"), "chat_messages", "turns", ["turn_id"], ["id"], ondelete="SET NULL"
    )
    op.create_unique_constraint(op.f("uq_chat_messages_turn_id_role"), "chat_messages", ["turn_id", "role"])


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("LOCK TABLE turns IN ACCESS EXCLUSIVE MODE")
    unfinished = (
        op.get_bind()
        .execute(sa.text("SELECT status, count(*) FROM turns WHERE status <> 'done' GROUP BY status ORDER BY status"))
        .all()
    )
    if unfinished:
        raise RuntimeError(
            "0008 downgrade 거부 -- 답하지 못한 말이 남아 있다(아무것도 지우지 않았다): "
            + " · ".join(f"{status} {count}건" for status, count in unfinished)
        )
    op.drop_constraint(op.f("uq_chat_messages_turn_id_role"), "chat_messages", type_="unique")
    op.drop_constraint(op.f("fk_chat_messages_turn_id_turns"), "chat_messages", type_="foreignkey")
    op.drop_column("chat_messages", "turn_id")
    op.drop_table("turns")
