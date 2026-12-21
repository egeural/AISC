from alembic import context

from app.database import engine
from app.executions import Execution
from app.terminal import Handoff  # noqa: F401

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Execution.metadata)
    with context.begin_transaction():
        context.run_migrations()
