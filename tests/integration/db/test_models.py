from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    EventDataRecord,
    EventSubmissionRecord,
    FieldProvenanceRecord,
    ReportRecord,
    TemplateRecord,
    TemplateSchemaRecord,
    UploadedFileRecord,
)
from app.domain.enums import (
    DocumentFormat,
    FileRole,
    ProcessingStatus,
    ProvenanceMethod,
    ReportStatus,
)
from app.domain.event_data import EventData
from app.domain.mapping import MappingResult
from app.domain.provenance import SourceReference
from app.domain.template_schema import TemplateSchema
from app.domain.validation import ValidationReport

pytestmark = pytest.mark.integration

SHA256 = "a" * 64


# ------------------------------------------------------------------------------ builders


def add_submission(session: Session, **overrides: object) -> EventSubmissionRecord:
    submission = EventSubmissionRecord(**overrides)
    session.add(submission)
    session.flush()
    return submission


def add_file(
    session: Session,
    role: FileRole,
    submission: EventSubmissionRecord | None = None,
    **overrides: object,
) -> UploadedFileRecord:
    values: dict[str, object] = {
        "original_filename": "report.docx",
        "extension": "docx",
        "size_bytes": 2048,
        "sha256": SHA256,
        "storage_key": f"uploads/{uuid4()}.docx",
    }
    values.update(overrides)
    record = UploadedFileRecord(
        role=role, submission_id=submission.id if submission else None, **values
    )
    session.add(record)
    session.flush()
    return record


def add_template(session: Session, **overrides: object) -> TemplateRecord:
    template_file = add_file(session, FileRole.TEMPLATE)
    values: dict[str, object] = {
        "name": "Activity report",
        "source_format": DocumentFormat.DOCX,
        "file_id": template_file.id,
    }
    values.update(overrides)
    template = TemplateRecord(**values)
    session.add(template)
    session.flush()
    return template


def add_schema(
    session: Session, template: TemplateRecord, schema: TemplateSchema, version: int = 1
) -> TemplateSchemaRecord:
    record = TemplateSchemaRecord(template_id=template.id, version=version, definition=schema)
    session.add(record)
    session.flush()
    return record


def add_report(session: Session, schema: TemplateSchema, **overrides: object) -> ReportRecord:
    template = add_template(session)
    schema_record = add_schema(session, template, schema)
    submission = add_submission(session)
    values: dict[str, object] = {
        "template_id": template.id,
        "template_schema_id": schema_record.id,
        "submission_id": submission.id,
    }
    values.update(overrides)
    report = ReportRecord(**values)
    session.add(report)
    session.flush()
    return report


# ----------------------------------------------------------------------- JSON columns


def test_json_columns_round_trip_through_postgresql(
    session: Session,
    sample_template_schema: TemplateSchema,
    sample_event_data: EventData,
    sample_mapping_result: MappingResult,
    sample_validation_report: ValidationReport,
) -> None:
    report = add_report(
        session,
        sample_template_schema,
        mapping=sample_mapping_result,
        event_data=sample_event_data,
        validation=sample_validation_report,
    )
    session.add(EventDataRecord(submission_id=report.submission_id, data=sample_event_data))
    session.flush()
    session.expire_all()

    loaded = session.get(ReportRecord, report.id)
    schema_record = session.scalars(
        select(TemplateSchemaRecord).where(TemplateSchemaRecord.id == report.template_schema_id)
    ).one()
    event_data_record = session.scalars(
        select(EventDataRecord).where(EventDataRecord.submission_id == report.submission_id)
    ).one()

    assert loaded is not None
    assert loaded.mapping == sample_mapping_result
    assert loaded.event_data == sample_event_data
    assert loaded.validation == sample_validation_report
    assert schema_record.definition == sample_template_schema
    assert event_data_record.data == sample_event_data


def test_missing_json_values_are_stored_as_sql_null(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    report = add_report(session, sample_template_schema)

    row = session.execute(
        text(
            "SELECT mapping IS NULL AS m, event_data IS NULL AS e, validation IS NULL AS v "
            "FROM reports WHERE id = :id"
        ),
        {"id": report.id},
    ).one()

    assert (row.m, row.e, row.v) == (True, True, True)


def test_provenance_sources_round_trip(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    report = add_report(session, sample_template_schema)
    sources = [
        SourceReference(method=ProvenanceMethod.USER_EDIT),
        SourceReference(
            file_id=uuid4(),
            file_role=FileRole.EVENT_DOCUMENT,
            method=ProvenanceMethod.EXTRACTED,
            locator="page=1",
        ),
    ]
    record = FieldProvenanceRecord(
        report_id=report.id, field_path="details.event_name", sources=sources, note="edited"
    )
    session.add(record)
    session.flush()
    session.expire_all()

    loaded = session.scalars(
        select(FieldProvenanceRecord).where(FieldProvenanceRecord.report_id == report.id)
    ).one()

    assert loaded.sources == sources
    assert loaded.note == "edited"


# ---------------------------------------------------------------- defaults and timestamps


def test_defaults_are_applied_on_insert(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    submission = add_submission(session)
    template = add_template(session)
    report = add_report(session, sample_template_schema)

    assert submission.status is ProcessingStatus.PENDING
    assert template.status is ProcessingStatus.PENDING
    assert report.status is ReportStatus.GENERATING
    for record in (submission, template, report):
        assert isinstance(record.id, UUID)
        assert record.created_at.tzinfo is not None
        assert record.updated_at.tzinfo is not None


def test_updated_at_is_refreshed_on_update(session: Session) -> None:
    submission = add_submission(session)
    past = datetime(2000, 1, 1, tzinfo=UTC)
    session.execute(
        update(EventSubmissionRecord)
        .where(EventSubmissionRecord.id == submission.id)
        .values(updated_at=past)
    )
    session.refresh(submission)
    assert submission.updated_at == past

    submission.status = ProcessingStatus.PROCESSING
    session.flush()

    assert submission.updated_at > past


# ------------------------------------------------------------------ uploaded_files rules


def test_template_files_must_not_belong_to_a_submission(session: Session) -> None:
    submission = add_submission(session)

    with pytest.raises(IntegrityError):
        add_file(session, FileRole.TEMPLATE, submission)


@pytest.mark.parametrize(
    "role", [FileRole.EVENT_DOCUMENT, FileRole.ATTENDANCE, FileRole.FEEDBACK, FileRole.IMAGE]
)
def test_event_files_must_belong_to_a_submission(session: Session, role: FileRole) -> None:
    with pytest.raises(IntegrityError):
        add_file(session, role)


def test_event_file_with_a_submission_is_valid(session: Session) -> None:
    submission = add_submission(session)

    assert add_file(session, FileRole.IMAGE, submission, extension="jpg").id is not None


@pytest.mark.parametrize("override", [{"size_bytes": -1}, {"sha256": "abc"}])
def test_invalid_file_values_are_rejected(session: Session, override: dict[str, object]) -> None:
    submission = add_submission(session)

    with pytest.raises(IntegrityError):
        add_file(session, FileRole.IMAGE, submission, **override)


def test_storage_keys_are_unique(session: Session) -> None:
    add_file(session, FileRole.TEMPLATE, storage_key="templates/one.docx")

    with pytest.raises(IntegrityError):
        add_file(session, FileRole.TEMPLATE, storage_key="templates/one.docx")


# ------------------------------------------------------------------ uniqueness rules


def test_a_file_can_back_only_one_template(session: Session) -> None:
    template = add_template(session)

    with pytest.raises(IntegrityError):
        add_template(session, file_id=template.file_id)


def test_schema_versions_are_unique_per_template(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    template = add_template(session)
    add_schema(session, template, sample_template_schema, version=1)

    add_schema(session, template, sample_template_schema, version=2)
    with pytest.raises(IntegrityError):
        add_schema(session, template, sample_template_schema, version=1)


def test_schema_version_must_be_positive(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    template = add_template(session)

    with pytest.raises(IntegrityError):
        add_schema(session, template, sample_template_schema, version=0)


def test_a_submission_has_one_event_data_record(
    session: Session, sample_event_data: EventData
) -> None:
    submission = add_submission(session)
    session.add(EventDataRecord(submission_id=submission.id, data=sample_event_data))
    session.flush()

    session.add(EventDataRecord(submission_id=submission.id, data=sample_event_data))
    with pytest.raises(IntegrityError):
        session.flush()


def test_provenance_paths_are_unique_per_report(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    report = add_report(session, sample_template_schema)
    sources = [SourceReference(method=ProvenanceMethod.USER_EDIT)]
    session.add(
        FieldProvenanceRecord(report_id=report.id, field_path="details.venue", sources=sources)
    )
    session.flush()

    session.add(
        FieldProvenanceRecord(report_id=report.id, field_path="details.venue", sources=sources)
    )
    with pytest.raises(IntegrityError):
        session.flush()


# --------------------------------------------------------------- status and state rules


def test_database_rejects_values_outside_the_enum(session: Session) -> None:
    template = add_template(session)

    with pytest.raises(IntegrityError):
        session.execute(
            text("UPDATE templates SET status = 'bogus' WHERE id = :id"), {"id": template.id}
        )


@pytest.mark.parametrize(
    ("status", "error_code"),
    [(ProcessingStatus.FAILED, None), (ProcessingStatus.COMPLETED, "some_error")],
)
def test_template_error_code_must_match_status(
    session: Session, status: ProcessingStatus, error_code: str | None
) -> None:
    with pytest.raises(IntegrityError):
        add_template(session, status=status, error_code=error_code)


@pytest.mark.parametrize(
    ("status", "error_code"),
    [(ProcessingStatus.FAILED, None), (ProcessingStatus.PENDING, "some_error")],
)
def test_submission_error_code_must_match_status(
    session: Session, status: ProcessingStatus, error_code: str | None
) -> None:
    with pytest.raises(IntegrityError):
        add_submission(session, status=status, error_code=error_code)


@pytest.mark.parametrize(
    ("status", "error_code"),
    [(ReportStatus.FAILED, None), (ReportStatus.DRAFT, "some_error")],
)
def test_report_error_code_must_match_status(
    session: Session,
    sample_template_schema: TemplateSchema,
    status: ReportStatus,
    error_code: str | None,
) -> None:
    with pytest.raises(IntegrityError):
        add_report(session, sample_template_schema, status=status, error_code=error_code)


def test_failed_records_with_an_error_code_are_valid(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    template = add_template(
        session,
        status=ProcessingStatus.FAILED,
        error_code="document_parsing_error",
        error_message="The file could not be parsed.",
    )
    report = add_report(
        session, sample_template_schema, status=ReportStatus.FAILED, error_code="rendering_error"
    )

    assert template.error_code == "document_parsing_error"
    assert report.error_code == "rendering_error"


def test_report_cannot_be_exported_without_approval(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    with pytest.raises(IntegrityError):
        add_report(
            session,
            sample_template_schema,
            status=ReportStatus.EXPORTED,
            exported_at=datetime.now(UTC),
        )


def test_approved_report_can_be_exported(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    now = datetime.now(UTC)

    report = add_report(
        session,
        sample_template_schema,
        status=ReportStatus.EXPORTED,
        approved_at=now,
        exported_at=now,
        generation_duration_ms=4200,
    )

    assert report.generation_duration_ms == 4200


def test_generation_duration_cannot_be_negative(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    with pytest.raises(IntegrityError):
        add_report(session, sample_template_schema, generation_duration_ms=-1)


# ---------------------------------------------------------- foreign keys and cascades


def test_a_file_used_by_a_template_cannot_be_deleted(session: Session) -> None:
    template = add_template(session)

    with pytest.raises(IntegrityError):
        session.execute(delete(UploadedFileRecord).where(UploadedFileRecord.id == template.file_id))


def test_deleting_a_submission_removes_its_files_and_event_data(
    session: Session, sample_event_data: EventData
) -> None:
    submission = add_submission(session)
    add_file(session, FileRole.ATTENDANCE, submission, extension="xlsx")
    session.add(EventDataRecord(submission_id=submission.id, data=sample_event_data))
    session.flush()

    session.execute(delete(EventSubmissionRecord).where(EventSubmissionRecord.id == submission.id))

    files = session.scalar(
        select(func.count())
        .select_from(UploadedFileRecord)
        .where(UploadedFileRecord.submission_id == submission.id)
    )
    event_data = session.scalar(
        select(func.count())
        .select_from(EventDataRecord)
        .where(EventDataRecord.submission_id == submission.id)
    )
    assert (files, event_data) == (0, 0)


def test_deleting_a_template_removes_its_schemas(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    template = add_template(session)
    add_schema(session, template, sample_template_schema)

    session.execute(delete(TemplateRecord).where(TemplateRecord.id == template.id))

    remaining = session.scalar(
        select(func.count())
        .select_from(TemplateSchemaRecord)
        .where(TemplateSchemaRecord.template_id == template.id)
    )
    assert remaining == 0


def test_templates_and_submissions_used_by_a_report_cannot_be_deleted(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    report = add_report(session, sample_template_schema)

    with pytest.raises(IntegrityError):
        session.execute(delete(TemplateRecord).where(TemplateRecord.id == report.template_id))


def test_submission_used_by_a_report_cannot_be_deleted(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    report = add_report(session, sample_template_schema)

    with pytest.raises(IntegrityError):
        session.execute(
            delete(EventSubmissionRecord).where(EventSubmissionRecord.id == report.submission_id)
        )


def test_deleting_a_report_removes_its_provenance(
    session: Session, sample_template_schema: TemplateSchema
) -> None:
    report = add_report(session, sample_template_schema)
    session.add(
        FieldProvenanceRecord(
            report_id=report.id,
            field_path="details.event_name",
            sources=[SourceReference(method=ProvenanceMethod.USER_EDIT)],
        )
    )
    session.flush()

    session.execute(delete(ReportRecord).where(ReportRecord.id == report.id))

    remaining = session.scalar(
        select(func.count())
        .select_from(FieldProvenanceRecord)
        .where(FieldProvenanceRecord.report_id == report.id)
    )
    assert remaining == 0
