"""Distinguish approved plans from completed work."""

from alembic import op

revision = "0010"
down_revision = "0009"


def states(plans):
    op.drop_constraint("tasks_status_check", "tasks")
    allowed = "'draft','pending','cancelled','cancelling','completed'"
    if plans:
        allowed += ",'planned'"
    op.create_check_constraint("tasks_status_check", "tasks", f"status IN ({allowed})")


def upgrade():
    states(True)


def downgrade():
    states(False)
