from alembic import context

from app.database import engine
from app.tasks import Task

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Task.metadata)
    with context.begin_transaction():
        context.run_migrations()
