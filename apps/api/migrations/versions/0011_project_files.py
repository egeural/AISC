"""Keep selected project files separate from execution attempts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011"
down_revision = "0010"


def constraints(project):
    for column in ("filename", "size_bytes"):
        op.drop_constraint(f"artifacts_{column}_check", "artifacts")
    files = "'WorkoutSummary.tsx','Component.tsx','Plan.json'"
    if project:
        files += ",'Changes.json'"
    op.create_check_constraint(
        "artifacts_filename_check", "artifacts", f"filename IN ({files})"
    )
    size = (
        "CASE WHEN filename='Changes.json' THEN 131072 ELSE 8192 END"
        if project
        else "8192"
    )
    op.create_check_constraint(
        "artifacts_size_bytes_check", "artifacts", f"size_bytes BETWEEN 1 AND {size}"
    )


def upgrade():
    op.create_table(
        "project_files",
        sa.Column(
            "project_id", sa.Uuid, sa.ForeignKey("projects.id"), primary_key=True
        ),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("files", JSONB, nullable=False),
        sa.Column("original", JSONB, nullable=False),
    )
    constraints(True)


def downgrade():
    constraints(False)
    op.drop_table("project_files")
