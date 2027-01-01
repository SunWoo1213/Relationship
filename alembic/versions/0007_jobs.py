"""jobs, worker_heartbeat, events.promoted_at

Revision ID: 0007
Revises: 0006
Create Date: 2027-01-01 15:30:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TIMESTAMP = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column("events", sa.Column("promoted_at", TIMESTAMP, nullable=True))
    op.execute(
        """
        UPDATE events e SET promoted_at = seen.first_at
        FROM (
            SELECT item.value #>> '{}' AS event_id, t.output ->> 'person_id' AS person_id, min(t.created_at) AS first_at
            FROM agent_traces t
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE jsonb_typeof(t.output -> 'considered_event_ids')
                    WHEN 'array' THEN t.output -> 'considered_event_ids'
                    ELSE '[]'
                END
            ) AS item
            WHERE t.tool_name = 'memory' AND t.step = 'memory_promote'
            GROUP BY 1, 2
        ) seen
        WHERE e.id::text = seen.event_id AND e.person_id::text = seen.person_id
        """
    )
    op.create_index(
        "ix_events_person_id_unpromoted",
        "events",
        ["person_id"],
        postgresql_where=sa.text("promoted_at IS NULL"),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("person_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), server_default="queued", nullable=False),
        sa.Column("run_at", TIMESTAMP, server_default=sa.text("now()"), nullable=False),
        sa.Column("attempt", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lease_until", TIMESTAMP, nullable=True),
        sa.Column("ai_calls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", TIMESTAMP, server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", TIMESTAMP, nullable=True),
        sa.CheckConstraint("kind IN ('promote')", name=op.f("ck_jobs_kind_valid")),
        sa.CheckConstraint("status IN ('queued', 'running', 'done', 'dead')", name=op.f("ck_jobs_status_valid")),
        sa.CheckConstraint(
            "(status = 'running') = (lease_until IS NOT NULL)", name=op.f("ck_jobs_running_has_lease")
        ),
        sa.CheckConstraint(
            "(status IN ('done', 'dead')) = (finished_at IS NOT NULL)", name=op.f("ck_jobs_finished_has_time")
        ),
        sa.CheckConstraint("status <> 'dead' OR last_error IS NOT NULL", name=op.f("ck_jobs_dead_has_error")),
        sa.ForeignKeyConstraint(
            ["person_id"], ["persons.id"], name=op.f("fk_jobs_person_id_persons"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
    )
    op.create_index("ix_jobs_person_id", "jobs", ["person_id"])
    op.create_index("ix_jobs_queued", "jobs", ["run_at", "id"], postgresql_where=sa.text("status = 'queued'"))
    op.create_index(
        "uq_jobs_promote_queued", "jobs", ["person_id"], unique=True, postgresql_where=sa.text("status = 'queued'")
    )
    op.create_index(
        "uq_jobs_promote_running", "jobs", ["person_id"], unique=True, postgresql_where=sa.text("status = 'running'")
    )
    op.create_table(
        "worker_heartbeat",
        sa.Column("id", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("seen_at", TIMESTAMP, nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_worker_heartbeat_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_worker_heartbeat")),
    )


def downgrade() -> None:
    op.drop_table("worker_heartbeat")
    op.drop_table("jobs")
    op.drop_index("ix_events_person_id_unpromoted", table_name="events")
    op.drop_column("events", "promoted_at")
