"""Track Terminal approvals separately from managed execution attempts."""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade():
    op.create_table(
        "terminal_handoffs",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "task_id", sa.Uuid, sa.ForeignKey("tasks.id"), nullable=False, index=True
        ),
        sa.Column("task_version", sa.Integer, nullable=False),
        sa.Column("employee", sa.String(100), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.String(2000)),
        sa.CheckConstraint(
            "status IN ('waiting','approved','cancelled','expired',"
            "'blocked','completed','revise')"
        ),
        sa.CheckConstraint("provider IN ('Codex','Claude Code')"),
    )


def downgrade():
    op.drop_table("terminal_handoffs")
