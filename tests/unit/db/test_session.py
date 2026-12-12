from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.core.errors import ConfigurationError, NotFoundError, PersistenceError
from app.db.session import (
    check_database,
    create_db_engine,
    create_session_factory,
    normalize_database_url,
    session_scope,
)


@pytest.fixture
def sqlite_engine(tmp_path: Path) -> Iterator[Engine]:
    engine = create_engine(f"sqlite:///{tmp_path.as_posix()}/unit.db")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE item (name TEXT NOT NULL)"))
    yield engine
    engine.dispose()


def count_items(engine: Engine) -> int:
    with engine.connect() as connection:
        return int(connection.execute(text("SELECT count(*) FROM item")).scalar_one())


def insert_item(session_execute: object, name: str = "a") -> None:
    session_execute.execute(text("INSERT INTO item (name) VALUES (:name)"), {"name": name})  # type: ignore[attr-defined]


# ------------------------------------------------------------------------- URL / engine


def test_plain_postgresql_url_selects_psycopg() -> None:
    url = normalize_database_url("postgresql://user:pw@db.example:5432/app")

    assert url.drivername == "postgresql+psycopg"
    assert url.username == "user"
    assert url.password == "pw"
    assert url.host == "db.example"
    assert url.port == 5432
    assert url.database == "app"


def test_psycopg_url_is_kept() -> None:
    url = normalize_database_url("postgresql+psycopg://user:pw@db.example/app")

    assert url.drivername == "postgresql+psycopg"


def test_other_drivers_are_rejected_without_leaking_the_password() -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        normalize_database_url("postgresql+psycopg2://user:topsecret@db.example/app")

    assert "psycopg" in exc_info.value.message
    assert "topsecret" not in exc_info.value.message
    assert exc_info.value.details == {"driver": "postgresql+psycopg2"}


def test_unparseable_url_is_a_configuration_error() -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        normalize_database_url("definitely not a url")

    assert exc_info.value.__cause__ is None


def test_engine_uses_the_configured_database(
    required_env: dict[str, str],
) -> None:
    engine = create_db_engine(Settings(_env_file=None))  # type: ignore[call-arg]

    try:
        assert engine.dialect.name == "postgresql"
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.database == "report_generator_test"
        assert engine.url.password == "test-password"
    finally:
        engine.dispose()


# ------------------------------------------------------------------------ session_scope


def test_scope_commits_on_success(sqlite_engine: Engine) -> None:
    factory = create_session_factory(sqlite_engine)

    with session_scope(factory) as session:
        insert_item(session)

    assert count_items(sqlite_engine) == 1


def test_scope_closes_the_session(sqlite_engine: Engine) -> None:
    factory = create_session_factory(sqlite_engine)

    with session_scope(factory) as session:
        insert_item(session)

    assert session.in_transaction() is False


def test_scope_rolls_back_and_reraises_application_errors(sqlite_engine: Engine) -> None:
    factory = create_session_factory(sqlite_engine)

    with pytest.raises(NotFoundError, match="template 7"), session_scope(factory) as session:
        insert_item(session)
        raise NotFoundError("template 7 not found")

    assert count_items(sqlite_engine) == 0


def test_scope_rolls_back_on_unexpected_errors(sqlite_engine: Engine) -> None:
    factory = create_session_factory(sqlite_engine)

    with pytest.raises(RuntimeError, match="boom"), session_scope(factory) as session:
        insert_item(session)
        raise RuntimeError("boom")

    assert count_items(sqlite_engine) == 0


def test_scope_translates_database_errors(sqlite_engine: Engine) -> None:
    factory = create_session_factory(sqlite_engine)

    with pytest.raises(PersistenceError) as exc_info, session_scope(factory) as session:
        insert_item(session)
        session.execute(text("SELECT * FROM table_that_does_not_exist"))

    assert isinstance(exc_info.value.__cause__, SQLAlchemyError)
    assert "table_that_does_not_exist" not in exc_info.value.message
    assert count_items(sqlite_engine) == 0


def test_objects_stay_readable_after_commit(sqlite_engine: Engine) -> None:
    factory = create_session_factory(sqlite_engine)

    with session_scope(factory) as session:
        value = session.execute(text("SELECT 'kept' AS word")).one()

    assert value.word == "kept"


# --------------------------------------------------------------------- check_database


def test_check_database_succeeds_when_reachable(sqlite_engine: Engine) -> None:
    check_database(sqlite_engine)


def test_check_database_reports_an_unreachable_database(
    required_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secretpw@127.0.0.1:1/missing")
    engine = create_db_engine(Settings(_env_file=None))  # type: ignore[call-arg]

    try:
        with pytest.raises(PersistenceError) as exc_info:
            check_database(engine)
    finally:
        engine.dispose()

    assert exc_info.value.message == "The database is not reachable."
    assert "secretpw" not in str(exc_info.value)
