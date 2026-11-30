from alembic import context
from sqlalchemy import Connection

from app.db import create_database_engine, database_url
from app.models import Base


def run_online(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=database_url(),
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
elif "connection" in context.config.attributes:
    run_online(context.config.attributes["connection"])
else:
    engine = create_database_engine()
    try:
        with engine.connect() as connection:
            run_online(connection)
    finally:
        engine.dispose()
