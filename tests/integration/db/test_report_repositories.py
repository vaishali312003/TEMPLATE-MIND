from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.errors import InvalidInputError, InvalidStateError, NotFoundError
from app.db.models import ReportRecord
from app.db.repositories import ReportRepository
from app.domain.enums import ReportStatus
from app.domain.event_data import EventData
from app.domain.mapping import MappingResult
from app.domain.validation import ValidationReport

pytestmark = pytest.mark.integration


@pytest.fixture
def draft_report(
    make_report: Callable[[], ReportRecord],
    reports: ReportRepository,
    sample_mapping_result: MappingResult,
    sample_event_data: EventData,
    sample_validation_report: ValidationReport,
) -> ReportRecord:
    report = make_report()
    return reports.mark_draft(
        report.id,
        mapping=sample_mapping_result,
        event_data=sample_event_data,
        validation=sample_validation_report,
        draft_docx_key="reports/r1/draft.docx",
        draft_pdf_key="reports/r1/draft.pdf",
        generation_duration_ms=4200,
    )


# ------------------------------------------------------------------------------ create


def test_a_new_report_is_generating_and_empty(make_report: Callable[[], ReportRecord]) -> None:
    report = make_report()

    assert report.status is ReportStatus.GENERATING
    assert report.mapping is None
    assert report.event_data is None
    assert report.validation is None
    assert report.draft_docx_key is None
    assert report.approved_at is None


@pytest.mark.parametrize(
    ("missing", "code"),
    [
        ("template_id", "template_not_found"),
        ("template_schema_id", "template_schema_not_found"),
        ("submission_id", "submission_not_found"),
    ],
)
def test_create_rejects_unknown_references(
    make_prerequisites: Callable[[], Any], reports: ReportRepository, missing: str, code: str
) -> None:
    prerequisites = make_prerequisites()
    references = {
        "template_id": prerequisites.template.id,
        "template_schema_id": prerequisites.schema.id,
        "submission_id": prerequisites.submission.id,
    }
    references[missing] = uuid4()

    with pytest.raises(NotFoundError) as exc_info:
        reports.create(**references)

    assert exc_info.value.code == code


def test_create_rejects_a_schema_of_another_template(
    make_prerequisites: Callable[[], Any], reports: ReportRepository
) -> None:
    first, second = make_prerequisites(), make_prerequisites()

    with pytest.raises(InvalidInputError) as exc_info:
        reports.create(
            template_id=first.template.id,
            template_schema_id=second.schema.id,
            submission_id=first.submission.id,
        )

    assert exc_info.value.code == "template_schema_mismatch"


# --------------------------------------------------------------------------- generation


def test_mark_draft_stores_the_generation_result(
    session: Session,
    draft_report: ReportRecord,
    reports: ReportRepository,
    sample_mapping_result: MappingResult,
    sample_event_data: EventData,
    sample_validation_report: ValidationReport,
) -> None:
    session.expire_all()

    loaded = reports.require(draft_report.id)

    assert loaded.status is ReportStatus.DRAFT
    assert loaded.mapping == sample_mapping_result
    assert loaded.event_data == sample_event_data
    assert loaded.validation == sample_validation_report
    assert loaded.draft_docx_key == "reports/r1/draft.docx"
    assert loaded.draft_pdf_key == "reports/r1/draft.pdf"
    assert loaded.generation_duration_ms == 4200


def test_a_draft_cannot_be_generated_again(
    draft_report: ReportRecord,
    reports: ReportRepository,
    sample_mapping_result: MappingResult,
    sample_event_data: EventData,
    sample_validation_report: ValidationReport,
) -> None:
    with pytest.raises(InvalidStateError):
        reports.mark_draft(
            draft_report.id,
            mapping=sample_mapping_result,
            event_data=sample_event_data,
            validation=sample_validation_report,
            draft_docx_key="a",
            draft_pdf_key="b",
            generation_duration_ms=1,
        )


def test_a_generating_report_can_fail(
    make_report: Callable[[], ReportRecord], reports: ReportRepository
) -> None:
    report = make_report()

    failed = reports.mark_failed(
        report.id, error_code="rendering_error", error_message="The renderer crashed."
    )

    assert failed.status is ReportStatus.FAILED
    assert failed.error_code == "rendering_error"
    assert failed.error_message == "The renderer crashed."


def test_a_draft_cannot_be_marked_failed(
    draft_report: ReportRecord, reports: ReportRepository
) -> None:
    with pytest.raises(InvalidStateError):
        reports.mark_failed(draft_report.id, error_code="x", error_message="y")


# ----------------------------------------------------------------------------- review


def test_save_review_replaces_the_content_of_a_draft(
    session: Session, draft_report: ReportRecord, reports: ReportRepository
) -> None:
    corrected = EventData()
    revalidated = ValidationReport()

    reports.save_review(
        draft_report.id,
        event_data=corrected,
        validation=revalidated,
        draft_docx_key="reports/r1/draft-2.docx",
        draft_pdf_key="reports/r1/draft-2.pdf",
    )
    session.expire_all()

    loaded = reports.require(draft_report.id)
    assert loaded.status is ReportStatus.DRAFT
    assert loaded.event_data == corrected
    assert loaded.validation == revalidated
    assert loaded.draft_docx_key == "reports/r1/draft-2.docx"
    assert loaded.draft_pdf_key == "reports/r1/draft-2.pdf"


def test_save_review_is_only_possible_for_drafts(
    make_report: Callable[[], ReportRecord], reports: ReportRepository, draft_report: ReportRecord
) -> None:
    generating = make_report()
    with pytest.raises(InvalidStateError):
        reports.save_review(
            generating.id,
            event_data=EventData(),
            validation=ValidationReport(),
            draft_docx_key="a",
            draft_pdf_key="b",
        )

    reports.approve(draft_report.id)
    with pytest.raises(InvalidStateError):
        reports.save_review(
            draft_report.id,
            event_data=EventData(),
            validation=ValidationReport(),
            draft_docx_key="a",
            draft_pdf_key="b",
        )


# -------------------------------------------------------------------- approval and export


def test_full_lifecycle(
    session: Session, draft_report: ReportRecord, reports: ReportRepository
) -> None:
    approved = reports.approve(draft_report.id)
    assert approved.status is ReportStatus.APPROVED
    assert approved.approved_at is not None

    exported = reports.mark_exported(
        draft_report.id,
        final_docx_key="reports/r1/final.docx",
        final_pdf_key="reports/r1/final.pdf",
    )
    session.expire_all()

    loaded = reports.require(draft_report.id)
    assert loaded.status is ReportStatus.EXPORTED
    assert loaded.final_docx_key == "reports/r1/final.docx"
    assert loaded.final_pdf_key == "reports/r1/final.pdf"
    assert loaded.exported_at is not None
    assert exported.approved_at == approved.approved_at
    with pytest.raises(InvalidStateError):
        reports.approve(draft_report.id)


def test_a_report_cannot_be_exported_without_approval(
    draft_report: ReportRecord, reports: ReportRepository
) -> None:
    with pytest.raises(InvalidStateError) as exc_info:
        reports.mark_exported(draft_report.id, final_docx_key="a", final_pdf_key="b")

    assert exc_info.value.details["current"] == "draft"
    assert exc_info.value.details["target"] == "exported"


def test_only_drafts_can_be_approved(
    make_report: Callable[[], ReportRecord], reports: ReportRepository
) -> None:
    generating = make_report()

    with pytest.raises(InvalidStateError):
        reports.approve(generating.id)


def test_a_report_cannot_be_exported_twice(
    draft_report: ReportRecord, reports: ReportRepository
) -> None:
    reports.approve(draft_report.id)
    reports.mark_exported(draft_report.id, final_docx_key="a", final_pdf_key="b")

    with pytest.raises(InvalidStateError):
        reports.mark_exported(draft_report.id, final_docx_key="c", final_pdf_key="d")


# --------------------------------------------------------------------------- listing


def test_unknown_reports_are_not_found(reports: ReportRepository) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        reports.require(uuid4())
    assert exc_info.value.code == "report_not_found"

    with pytest.raises(NotFoundError):
        reports.approve(uuid4())


def test_list_recent_returns_newest_first_with_paging(
    session: Session, make_report: Callable[[], ReportRecord], reports: ReportRepository
) -> None:
    oldest, middle, newest = make_report(), make_report(), make_report()
    for record, year in ((oldest, 2021), (middle, 2022), (newest, 2023)):
        session.execute(
            update(ReportRecord)
            .where(ReportRecord.id == record.id)
            .values(created_at=datetime(year, 1, 1, tzinfo=UTC))
        )
    session.expire_all()

    assert [r.id for r in reports.list_recent()] == [newest.id, middle.id, oldest.id]
    assert [r.id for r in reports.list_recent(limit=1, offset=1)] == [middle.id]
    with pytest.raises(InvalidInputError):
        reports.list_recent(limit=0)
