"""Manual assignments with independent project and employee history."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("project_id", sa.Uuid, sa.ForeignKey("projects.id"), nullable=False),
        sa.Column(
            "employee_id", sa.Uuid, sa.ForeignKey("employees.id"), nullable=False
        ),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.String(8000), nullable=False),
        sa.Column("acceptance_criteria", sa.ARRAY(sa.String(500)), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft','pending','cancelled')"),
        sa.CheckConstraint("version > 0"),
        sa.CheckConstraint("title ~ '[^[:space:]]' AND description ~ '[^[:space:]]'"),
        sa.CheckConstraint("cardinality(acceptance_criteria) BETWEEN 1 AND 30"),
    )
    op.create_index("ix_tasks_project_id", "tasks", ["project_id"])


def downgrade() -> None:
    op.drop_table("tasks")
