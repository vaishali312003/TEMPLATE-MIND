"""Alembic environment.

The database URL comes from application settings (``DATABASE_URL``); nothing is configured in
alembic.ini. Programmatic callers (the test suite) can pass an existing connection through
``config.attributes["connection"]``.
"""

from alembic import context
from sqlalchemy import Connection, create_engine, pool

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db import models  # noqa: F401  (registers every table on Base.metadata)
from app.db.base import Base
from app.db.session import normalize_database_url

config = context.config
target_metadata = Base.metadata


def _configure_and_run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    """Emit SQL without connecting to a database (``alembic upgrade head --sql``)."""
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure_and_run(connection)
        return

    settings = get_settings()
    configure_logging(settings)
    engine = create_engine(
        normalize_database_url(settings.database_url.get_secret_value()),
        poolclass=pool.NullPool,
        hide_parameters=True,
    )
    try:
        with engine.connect() as connection:
            _configure_and_run(connection)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
