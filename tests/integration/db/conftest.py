"""Fixtures for tests that run against a real PostgreSQL database.

Set TEST_DATABASE_URL to a *dedicated* database whose name contains "test". The suite drops and
recreates the ``public`` schema of that database and then builds it with the Alembic migrations,
so everything in it is lost.
"""

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db.session import normalize_database_url

ALEMBIC_INI = Path(__file__).resolve().parents[3] / "alembic.ini"


def _migrate(engine: Engine, action: Callable[[Config, str], None], revision: str) -> None:
    config = Config(str(ALEMBIC_INI))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        action(config, revision)


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set; PostgreSQL integration tests were not run")
    database_name = make_url(url).database or ""
    if "test" not in database_name.lower():
        pytest.fail(
            "TEST_DATABASE_URL must point to a database whose name contains 'test': this suite "
            "drops and recreates the public schema."
        )
    return url


@pytest.fixture(scope="session")
def pg_engine(database_url: str) -> Iterator[Engine]:
    engine = create_engine(normalize_database_url(database_url))
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_engine(pg_engine: Engine) -> Engine:
    _migrate(pg_engine, command.upgrade, "head")
    return pg_engine


@pytest.fixture
def upgrade_to(migrated_engine: Engine) -> Callable[[str], None]:
    return lambda revision: _migrate(migrated_engine, command.upgrade, revision)


@pytest.fixture
def downgrade_to(migrated_engine: Engine) -> Callable[[str], None]:
    return lambda revision: _migrate(migrated_engine, command.downgrade, revision)


@pytest.fixture
def session(migrated_engine: Engine) -> Iterator[Session]:
    """A session whose work is rolled back after each test, savepoints included."""
    connection = migrated_engine.connect()
    transaction = connection.begin()
    db_session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield db_session
    finally:
        db_session.close()
        transaction.rollback()
        connection.close()
