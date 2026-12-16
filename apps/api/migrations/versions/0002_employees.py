"""Persist employee definitions independently of future execution attempts."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "employees",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("role", sa.String(120), nullable=False),
        sa.Column("personality", sa.String(2000), nullable=False),
        sa.Column("instructions", sa.String(12000), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active','disabled','archived')"),
        sa.CheckConstraint("version > 0"),
        sa.CheckConstraint("name ~ '[^[:space:]]' AND role ~ '[^[:space:]]'"),
        sa.CheckConstraint("instructions ~ '[^[:space:]]'"),
    )


def downgrade() -> None:
    op.drop_table("employees")
