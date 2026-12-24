from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError, InvalidStateError, NotFoundError
from app.db.models import TemplateRecord
from app.db.repositories import (
    EventSubmissionRepository,
    TemplateRepository,
    TemplateSchemaRepository,
    UploadedFileRepository,
)
from app.domain.enums import DocumentFormat, FileRole, ProcessingStatus
from app.domain.template_schema import TemplateSchema

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------- templates


def test_a_new_template_is_pending(make_template: Callable[[], TemplateRecord]) -> None:
    template = make_template()

    assert template.status is ProcessingStatus.PENDING
    assert template.source_format is DocumentFormat.DOCX
    assert template.name == "Activity report"


def test_a_file_can_back_only_one_template(
    make_template: Callable[[], TemplateRecord], templates: TemplateRepository
) -> None:
    template = make_template()

    with pytest.raises(ConflictError) as exc_info:
        templates.create(name="Other", source_format=DocumentFormat.DOCX, file_id=template.file_id)

    assert exc_info.value.code == "template_file_in_use"


def test_an_unknown_file_is_not_found_and_the_session_stays_usable(
    make_template: Callable[[], TemplateRecord], templates: TemplateRepository
) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        templates.create(name="Other", source_format=DocumentFormat.PDF, file_id=uuid4())

    assert exc_info.value.code == "file_not_found"
    assert make_template().id is not None


def test_a_template_requires_a_template_file(
    files: UploadedFileRepository,
    submissions: EventSubmissionRepository,
    templates: TemplateRepository,
) -> None:
    submission = submissions.create()
    event_file = files.add(
        role=FileRole.ATTENDANCE,
        submission_id=submission.id,
        original_filename="attendance.xlsx",
        extension="xlsx",
        size_bytes=10,
        sha256="b" * 64,
        storage_key=f"submissions/{uuid4()}.xlsx",
    )

    with pytest.raises(InvalidInputError) as exc_info:
        templates.create(
            name="Bad", source_format=DocumentFormat.DOCX, file_id=event_file.id
        )

    assert exc_info.value.code == "invalid_template_file"
    assert templates.list_recent() == []


def test_template_format_must_match_the_file(
    files: UploadedFileRepository, templates: TemplateRepository
) -> None:
    template_file = files.add(
        role=FileRole.TEMPLATE,
        submission_id=None,
        original_filename="template.docx",
        extension="docx",
        size_bytes=10,
        sha256="c" * 64,
        storage_key=f"templates/{uuid4()}.docx",
    )

    with pytest.raises(InvalidInputError) as exc_info:
        templates.create(
            name="Mislabeled", source_format=DocumentFormat.PDF, file_id=template_file.id
        )

    assert exc_info.value.code == "template_format_mismatch"


def test_analysis_lifecycle_including_reanalysis(
    make_template: Callable[[], TemplateRecord], templates: TemplateRepository
) -> None:
    template = make_template()

    assert templates.mark_processing(template.id).status is ProcessingStatus.PROCESSING
    assert templates.mark_completed(template.id).status is ProcessingStatus.COMPLETED
    assert templates.mark_processing(template.id).status is ProcessingStatus.PROCESSING
    assert templates.mark_completed(template.id).status is ProcessingStatus.COMPLETED


def test_failure_and_retry(
    make_template: Callable[[], TemplateRecord], templates: TemplateRepository
) -> None:
    template = make_template()
    templates.mark_processing(template.id)

    failed = templates.mark_failed(
        template.id, error_code="document_parsing_error", error_message="Cannot open the file."
    )
    assert failed.status is ProcessingStatus.FAILED
    assert failed.error_code == "document_parsing_error"

    retried = templates.mark_processing(template.id)
    assert retried.status is ProcessingStatus.PROCESSING
    assert retried.error_code is None
    assert retried.error_message is None


def test_invalid_template_transitions_are_rejected(
    make_template: Callable[[], TemplateRecord], templates: TemplateRepository
) -> None:
    template = make_template()

    with pytest.raises(InvalidStateError):
        templates.mark_completed(template.id)
    with pytest.raises(InvalidStateError):
        templates.mark_failed(template.id, error_code="x", error_message="y")


def test_unknown_templates_are_not_found(templates: TemplateRepository) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        templates.require(uuid4())

    assert exc_info.value.code == "template_not_found"


def test_list_recent_returns_newest_first_with_paging(
    session: Session,
    make_template: Callable[[], TemplateRecord],
    templates: TemplateRepository,
) -> None:
    oldest, middle, newest = make_template(), make_template(), make_template()
    for record, year in ((oldest, 2021), (middle, 2022), (newest, 2023)):
        session.execute(
            update(TemplateRecord)
            .where(TemplateRecord.id == record.id)
            .values(created_at=datetime(year, 1, 1, tzinfo=UTC))
        )
    session.expire_all()

    assert [t.id for t in templates.list_recent()] == [newest.id, middle.id, oldest.id]
    assert [t.id for t in templates.list_recent(limit=2)] == [newest.id, middle.id]
    assert [t.id for t in templates.list_recent(limit=2, offset=2)] == [oldest.id]


@pytest.mark.parametrize(("limit", "offset"), [(0, 0), (201, 0), (10, -1)])
def test_list_recent_rejects_invalid_paging(
    templates: TemplateRepository, limit: int, offset: int
) -> None:
    with pytest.raises(InvalidInputError) as exc_info:
        templates.list_recent(limit=limit, offset=offset)

    assert exc_info.value.code == "invalid_pagination"


# ------------------------------------------------------------------------------ schemas


def test_schema_versions_increment_per_template(
    make_template: Callable[[], TemplateRecord],
    template_schemas: TemplateSchemaRepository,
    sample_template_schema: TemplateSchema,
) -> None:
    template, other = make_template(), make_template()

    versions = [
        template_schemas.add_version(template_id=template.id, definition=sample_template_schema)
        for _ in range(3)
    ]
    other_first = template_schemas.add_version(
        template_id=other.id, definition=sample_template_schema
    )

    assert [v.version for v in versions] == [1, 2, 3]
    assert other_first.version == 1


def test_the_latest_version_is_returned(
    make_template: Callable[[], TemplateRecord],
    template_schemas: TemplateSchemaRepository,
    sample_template_schema: TemplateSchema,
) -> None:
    template = make_template()
    template_schemas.add_version(template_id=template.id, definition=sample_template_schema)
    latest = template_schemas.add_version(
        template_id=template.id, definition=sample_template_schema
    )

    assert template_schemas.get_latest(template.id) is latest
    assert template_schemas.require_latest(template.id).version == 2


def test_the_schema_definition_round_trips(
    session: Session,
    make_template: Callable[[], TemplateRecord],
    template_schemas: TemplateSchemaRepository,
    sample_template_schema: TemplateSchema,
) -> None:
    template = make_template()
    created = template_schemas.add_version(
        template_id=template.id, definition=sample_template_schema
    )
    session.expire_all()

    assert template_schemas.require(created.id).definition == sample_template_schema


def test_a_template_without_a_schema(
    make_template: Callable[[], TemplateRecord], template_schemas: TemplateSchemaRepository
) -> None:
    template = make_template()

    assert template_schemas.get_latest(template.id) is None
    with pytest.raises(NotFoundError) as exc_info:
        template_schemas.require_latest(template.id)
    assert exc_info.value.code == "template_schema_not_found"


def test_adding_a_version_for_an_unknown_template_is_not_found(
    template_schemas: TemplateSchemaRepository, sample_template_schema: TemplateSchema
) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        template_schemas.add_version(template_id=uuid4(), definition=sample_template_schema)

    assert exc_info.value.code == "template_not_found"


def test_files_fixture_is_wired(files: UploadedFileRepository) -> None:
    assert files.get(uuid4()) is None
