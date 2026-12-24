"""Fixtures for tests that run against a real PostgreSQL database.

Set TEST_DATABASE_URL to a *dedicated* database whose name contains "test". The suite drops and
recreates the ``public`` schema of that database and then builds it with the Alembic migrations,
so everything in it is lost.
"""

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db.models import (
    EventSubmissionRecord,
    ReportRecord,
    TemplateRecord,
    TemplateSchemaRecord,
)
from app.db.repositories import (
    EventDataRepository,
    EventSubmissionRepository,
    ProvenanceRepository,
    ReportRepository,
    TemplateRepository,
    TemplateSchemaRepository,
    UploadedFileRepository,
)
from app.db.session import normalize_database_url
from app.domain.enums import DocumentFormat, FileRole
from app.domain.template_schema import TemplateSchema

ALEMBIC_INI = Path(__file__).resolve().parents[3] / "alembic.ini"
SHA256 = "a" * 64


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


# ------------------------------------------------------------------------ repositories


@pytest.fixture
def files(session: Session) -> UploadedFileRepository:
    return UploadedFileRepository(session)


@pytest.fixture
def submissions(session: Session) -> EventSubmissionRepository:
    return EventSubmissionRepository(session)


@pytest.fixture
def templates(session: Session) -> TemplateRepository:
    return TemplateRepository(session)


@pytest.fixture
def template_schemas(session: Session) -> TemplateSchemaRepository:
    return TemplateSchemaRepository(session)


@pytest.fixture
def event_data_records(session: Session) -> EventDataRepository:
    return EventDataRepository(session)


@pytest.fixture
def reports(session: Session) -> ReportRepository:
    return ReportRepository(session)


@pytest.fixture
def provenance(session: Session) -> ProvenanceRepository:
    return ProvenanceRepository(session)


# ---------------------------------------------------------------------------- builders


@dataclass(frozen=True)
class ReportPrerequisites:
    template: TemplateRecord
    schema: TemplateSchemaRecord
    submission: EventSubmissionRecord


@pytest.fixture
def make_template(
    files: UploadedFileRepository, templates: TemplateRepository
) -> Callable[[], TemplateRecord]:
    def build() -> TemplateRecord:
        template_file = files.add(
            role=FileRole.TEMPLATE,
            submission_id=None,
            original_filename="template.docx",
            extension="docx",
            size_bytes=1024,
            sha256=SHA256,
            storage_key=f"templates/{uuid4()}.docx",
        )
        return templates.create(
            name="Activity report", source_format=DocumentFormat.DOCX, file_id=template_file.id
        )

    return build


@pytest.fixture
def make_prerequisites(
    make_template: Callable[[], TemplateRecord],
    template_schemas: TemplateSchemaRepository,
    submissions: EventSubmissionRepository,
    sample_template_schema: TemplateSchema,
) -> Callable[[], ReportPrerequisites]:
    def build() -> ReportPrerequisites:
        template = make_template()
        schema = template_schemas.add_version(
            template_id=template.id, definition=sample_template_schema
        )
        return ReportPrerequisites(template, schema, submissions.create())

    return build


@pytest.fixture
def make_report(
    make_prerequisites: Callable[[], ReportPrerequisites], reports: ReportRepository
) -> Callable[[], ReportRecord]:
    def build() -> ReportRecord:
        prerequisites = make_prerequisites()
        return reports.create(
            template_id=prerequisites.template.id,
            template_schema_id=prerequisites.schema.id,
            submission_id=prerequisites.submission.id,
        )

    return build
