"""Projects and their assigned employees."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("objective", sa.String(8000), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version > 0"),
        sa.CheckConstraint("name ~ '[^[:space:]]' AND objective ~ '[^[:space:]]'"),
    )
    op.create_table(
        "project_employees",
        sa.Column(
            "project_id", sa.Uuid, sa.ForeignKey("projects.id"), primary_key=True
        ),
        sa.Column(
            "employee_id", sa.Uuid, sa.ForeignKey("employees.id"), primary_key=True
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_table("project_employees")
    op.drop_table("projects")
