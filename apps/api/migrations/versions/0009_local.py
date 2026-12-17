"""Local team handoffs, source input and review decisions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"


def checks(up):
    statuses = "'draft','pending','cancelled','cancelling'"
    files = "'WorkoutSummary.tsx'"
    if up:
        statuses += ",'completed'"
        files += ",'Component.tsx','Plan.json'"
    for table, column, allowed in [
        ("tasks", "status", statuses),
        ("artifacts", "filename", files),
    ]:
        name = f"{table}_{column}_check"
        op.drop_constraint(name, table)
        op.create_check_constraint(name, table, f"{column} IN ({allowed})")


def upgrade():
    checks(True)
    op.add_column("tasks", sa.Column("depends_on", sa.Uuid, sa.ForeignKey("tasks.id")))
    op.add_column("tasks", sa.Column("source", sa.Text))
    op.add_column("executions", sa.Column("review", JSONB))
    op.add_column(
        "employees",
        sa.Column("local_enabled", sa.Boolean, nullable=False, server_default="true"),
    )
    op.add_column(
        "execution_control",
        sa.Column("daily_limit", sa.Integer, nullable=False, server_default="30"),
    )


def downgrade():
    checks(False)
    op.drop_column("execution_control", "daily_limit")
    op.drop_column("employees", "local_enabled")
    op.drop_column("executions", "review")
    op.drop_column("tasks", "source")
    op.drop_column("tasks", "depends_on")
