"""Durable fake execution queue and ordered history."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.create_table(
        "executions",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("task_id", sa.Uuid, sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("request_version", sa.Integer, nullable=False),
        sa.Column("attempt", sa.Integer, nullable=False),
        sa.Column("snapshot", JSONB, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("next_step_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("task_id", "request_version"),
        sa.UniqueConstraint("task_id", "attempt"),
        sa.CheckConstraint("attempt > 0 AND request_version > 0"),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed','cancelled')"
        ),
    )
    op.create_index(
        "one_active_per_task",
        "executions",
        ["task_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued','running')"),
    )
    op.create_index(
        "one_simulation_running",
        "executions",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_table(
        "execution_events",
        sa.Column(
            "execution_id", sa.Uuid, sa.ForeignKey("executions.id"), primary_key=True
        ),
        sa.Column("sequence", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(48), nullable=False),
        sa.Column("message", sa.String(240), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("sequence > 0"),
    )


def downgrade() -> None:
    op.drop_table("execution_events")
    op.drop_table("executions")
