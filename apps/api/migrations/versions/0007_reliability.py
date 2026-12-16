"""Persist deadlines, ownership, cleanup and the local stop switch."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
old = "'queued','running','succeeded','failed','cancelled'"


def constraints(up):
    op.drop_constraint("tasks_status_check", "tasks")
    op.drop_constraint("executions_status_check", "executions")
    tasks = "'draft','pending','cancelled'" + (",'cancelling'" if up else "")
    states = old + (",'stopping','timed_out','interrupted'" if up else "")
    op.create_check_constraint("tasks_status_check", "tasks", f"status IN ({tasks})")
    op.create_check_constraint(
        "executions_status_check", "executions", f"status IN ({states})"
    )
    op.drop_index("one_active_per_task", table_name="executions")
    active = "'queued','running'" + (",'stopping'" if up else "")
    op.create_index(
        "one_active_per_task",
        "executions",
        ["task_id"],
        unique=True,
        postgresql_where=sa.text(f"status IN ({active})"),
    )


def upgrade():
    constraints(True)
    op.create_table(
        "execution_control",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("paused", sa.Boolean, nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("id=1"),
    )
    op.execute("INSERT INTO execution_control (id,paused) VALUES (1,false)")
    for name in ["heartbeat_at", "deadline_at"]:
        op.add_column("executions", sa.Column(name, sa.DateTime(timezone=True)))
    op.add_column("executions", sa.Column("worker_id", sa.Uuid))
    op.add_column("executions", sa.Column("failure_code", sa.String(40)))
    op.add_column(
        "executions",
        sa.Column("retry_count", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "bounded_retries", "executions", "retry_count BETWEEN 0 AND 2"
    )
    op.execute("""UPDATE executions SET deadline_at=started_at + interval '30 seconds'
                  WHERE status='running'""")


def downgrade():
    # Refuse to discard lifecycle history that the previous release cannot read.
    constraints(False)
    op.drop_constraint("bounded_retries", "executions")
    for name in [
        "worker_id",
        "failure_code",
        "retry_count",
        "heartbeat_at",
        "deadline_at",
    ]:
        op.drop_column("executions", name)
    op.drop_table("execution_control")
