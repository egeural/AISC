"""Allow a bounded response and change report in the existing artifact store."""

from alembic import op

revision = "0013"
down_revision = "0012"


def constraints(reports):
    for field in ("filename", "size_bytes"):
        op.drop_constraint(f"artifacts_{field}_check", "artifacts")
    names = "'WorkoutSummary.tsx','Component.tsx','Plan.json','Changes.json'"
    limit = "CASE WHEN filename='Changes.json' THEN 131072 "
    if reports:
        names += ",'Report.json'"
        limit += "WHEN filename='Report.json' THEN 524288 "
    op.create_check_constraint(
        "artifacts_filename_check", "artifacts", f"filename IN ({names})"
    )
    op.create_check_constraint(
        "artifacts_size_bytes_check",
        "artifacts",
        f"size_bytes BETWEEN 1 AND {limit}ELSE 8192 END",
    )


def upgrade():
    constraints(True)


def downgrade():
    constraints(False)
