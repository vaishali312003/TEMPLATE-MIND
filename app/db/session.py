"""Engine and session management.

The engine is created once at application start (``create_db_engine``) and disposed at shutdown.
Sessions are short-lived units of work obtained through ``session_scope``; repositories receive
the session and never create their own.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import ConfigurationError, PersistenceError

logger = logging.getLogger(__name__)

PSYCOPG_DRIVER = "postgresql+psycopg"
CONNECT_TIMEOUT_SECONDS = 10


def normalize_database_url(raw_url: str) -> URL:
    """Parse the configured URL and select the installed driver (psycopg 3)."""
    try:
        url = make_url(raw_url)
    except ArgumentError:
        # "from None": the message of the original error could echo the URL, including its password.
        raise ConfigurationError("DATABASE_URL could not be parsed as a database URL") from None
    if url.drivername == "postgresql":
        return url.set(drivername=PSYCOPG_DRIVER)
    if url.drivername != PSYCOPG_DRIVER:
        raise ConfigurationError(
            "DATABASE_URL must use postgresql:// or postgresql+psycopg:// (psycopg 3 is the "
            "installed driver)",
            details={"driver": url.drivername},
        )
    return url


def create_db_engine(settings: Settings) -> Engine:
    url = normalize_database_url(settings.database_url.get_secret_value())
    return create_engine(
        url,
        pool_pre_ping=True,
        # Statement parameters can contain participant names or document text; keep them out of
        # error messages and logs.
        hide_parameters=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    # expire_on_commit=False: objects stay readable after the unit of work commits.
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Unit of work: commit on success, roll back on any failure, always close.

    Database errors become ``PersistenceError`` (the original is kept as ``__cause__``). Application
    errors raised by the caller pass through unchanged after the rollback.
    """
    session = factory()
    try:
        yield session
        session.commit()
    except SQLAlchemyError as error:
        session.rollback()
        logger.exception("database operation failed")
        raise PersistenceError("A database operation failed.") from error
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def check_database(engine: Engine) -> None:
    """Raise ``PersistenceError`` unless the database answers a trivial query."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.error("database health check failed", extra={"error_type": type(error).__name__})
        raise PersistenceError("The database is not reachable.") from error
