from alembic import context

from app.database import engine
from app.projects import Project

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Project.metadata)
    with context.begin_transaction():
        context.run_migrations()
