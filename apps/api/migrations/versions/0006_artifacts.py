"""Retain a single bounded text fixture per isolated execution."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.create_table(
        "artifacts",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "execution_id",
            sa.Uuid,
            sa.ForeignKey("executions.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("filename", sa.String(128), nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("size_bytes BETWEEN 1 AND 8192"),
        sa.CheckConstraint("octet_length(content) = size_bytes"),
        sa.CheckConstraint("filename = 'WorkoutSummary.tsx'"),
    )


def downgrade() -> None:
    op.drop_table("artifacts")
