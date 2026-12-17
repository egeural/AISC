"""Opt-in synthetic token limits and one reservation per offline attempt."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade():
    op.add_column(
        "employees",
        sa.Column(
            "offline_token_limit", sa.Integer, nullable=False, server_default="0"
        ),
    )
    op.create_check_constraint(
        "offline_limit", "employees", "offline_token_limit BETWEEN 0 AND 1000000"
    )
    op.create_table(
        "offline_usage",
        sa.Column(
            "execution_id", sa.Uuid, sa.ForeignKey("executions.id"), primary_key=True
        ),
        sa.Column(
            "employee_id",
            sa.Uuid,
            sa.ForeignKey("employees.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("reserved", sa.Integer, nullable=False),
        sa.Column("input_tokens", sa.Integer),
        sa.Column("cached_input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.CheckConstraint(
            "state IN ('reserved','authorized','recorded','unknown','released') "
            "AND reserved > 0"
        ),
    )


def downgrade():
    op.drop_table("offline_usage")
    op.drop_constraint("offline_limit", "employees")
    op.drop_column("employees", "offline_token_limit")
