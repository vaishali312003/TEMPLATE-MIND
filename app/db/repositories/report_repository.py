from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import InvalidInputError, InvalidStateError, NotFoundError
from app.db.base import utcnow
from app.db.models import (
    EventSubmissionRecord,
    ReportRecord,
    TemplateRecord,
    TemplateSchemaRecord,
)
from app.db.repositories.base import (
    DEFAULT_PAGE_SIZE,
    BaseRepository,
    invalid_transition,
    truncate_error_message,
    validate_page,
)
from app.domain.enums import ReportStatus
from app.domain.event_data import EventData
from app.domain.lifecycle import can_transition_report
from app.domain.mapping import MappingResult
from app.domain.validation import ValidationReport
from app.storage.keys import validate_storage_key


class ReportRepository(BaseRepository[ReportRecord]):
    """Generated reports: mapping, editable Event Data snapshot, validation and output files.

    Every status change follows ``app.domain.lifecycle``. Review edits are accepted only while
    the report is a draft.
    """

    def __init__(self, session: Session) -> None:
        super().__init__(session, ReportRecord, "report")

    def create(
        self, *, template_id: UUID, template_schema_id: UUID, submission_id: UUID
    ) -> ReportRecord:
        if self.session.get(TemplateRecord, template_id) is None:
            raise NotFoundError(
                "The template was not found.",
                code="template_not_found",
                details={"id": str(template_id)},
            )
        schema = self.session.get(TemplateSchemaRecord, template_schema_id)
        if schema is None:
            raise NotFoundError(
                "The template schema was not found.",
                code="template_schema_not_found",
                details={"id": str(template_schema_id)},
            )
        if schema.template_id != template_id:
            raise InvalidInputError(
                "The template schema does not belong to the template.",
                code="template_schema_mismatch",
                details={
                    "template_id": str(template_id),
                    "template_schema_id": str(template_schema_id),
                },
            )
        if self.session.get(EventSubmissionRecord, submission_id) is None:
            raise NotFoundError(
                "The event submission was not found.",
                code="submission_not_found",
                details={"id": str(submission_id)},
            )
        return self._add(
            ReportRecord(
                template_id=template_id,
                template_schema_id=template_schema_id,
                submission_id=submission_id,
                status=ReportStatus.GENERATING,
            )
        )

    def list_recent(self, *, limit: int = DEFAULT_PAGE_SIZE, offset: int = 0) -> list[ReportRecord]:
        """Reports, newest first."""
        validate_page(limit, offset)
        stmt = (
            select(ReportRecord)
            .order_by(ReportRecord.created_at.desc(), ReportRecord.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(stmt))

    def mark_draft(
        self,
        report_id: UUID,
        *,
        mapping: MappingResult,
        event_data: EventData,
        validation: ValidationReport,
        draft_docx_key: str,
        draft_pdf_key: str | None,
        generation_duration_ms: int,
    ) -> ReportRecord:
        """Store the generation result and open the report for review."""
        if generation_duration_ms < 0:
            raise InvalidInputError(
                "Generation duration cannot be negative.",
                code="invalid_generation_duration",
                details={"generation_duration_ms": generation_duration_ms},
            )
        validate_storage_key(draft_docx_key)
        if draft_pdf_key is not None:
            validate_storage_key(draft_pdf_key)
        record = self._transition(report_id, ReportStatus.DRAFT)
        record.mapping = mapping
        record.event_data = event_data
        record.validation = validation
        record.draft_docx_key = draft_docx_key
        record.draft_pdf_key = draft_pdf_key
        record.generation_duration_ms = generation_duration_ms
        self.session.flush()
        return record

    def mark_failed(self, report_id: UUID, *, error_code: str, error_message: str) -> ReportRecord:
        record = self._transition(report_id, ReportStatus.FAILED)
        record.error_code = error_code
        record.error_message = truncate_error_message(error_message)
        self.session.flush()
        return record

    def save_review(
        self,
        report_id: UUID,
        *,
        event_data: EventData,
        validation: ValidationReport,
        draft_docx_key: str,
        draft_pdf_key: str | None,
        mapping: MappingResult | None = None,
    ) -> ReportRecord:
        """Store the user's corrections: updated Event Data, re-validation and re-rendered draft."""
        validate_storage_key(draft_docx_key)
        if draft_pdf_key is not None:
            validate_storage_key(draft_pdf_key)
        record = self._lock(report_id)
        if record.status is not ReportStatus.DRAFT:
            raise InvalidStateError(
                "A report can only be edited while it is a draft.",
                details={"id": str(report_id), "current": str(record.status)},
            )
        record.event_data = event_data
        record.validation = validation
        if mapping is not None:
            record.mapping = mapping
        record.draft_docx_key = draft_docx_key
        record.draft_pdf_key = draft_pdf_key
        # Force the UPDATE even if a value equals (or is the same object as) the loaded one.
        flag_modified(record, "event_data")
        flag_modified(record, "validation")
        if mapping is not None:
            flag_modified(record, "mapping")
        self.session.flush()
        return record

    def approve(self, report_id: UUID) -> ReportRecord:
        record = self._transition(report_id, ReportStatus.APPROVED)
        record.approved_at = utcnow()
        self.session.flush()
        return record

    def mark_exported(
        self, report_id: UUID, *, final_docx_key: str, final_pdf_key: str | None
    ) -> ReportRecord:
        validate_storage_key(final_docx_key)
        if final_pdf_key is not None:
            validate_storage_key(final_pdf_key)
        record = self._transition(report_id, ReportStatus.EXPORTED)
        record.final_docx_key = final_docx_key
        record.final_pdf_key = final_pdf_key
        record.exported_at = utcnow()
        self.session.flush()
        return record

    def _transition(self, report_id: UUID, target: ReportStatus) -> ReportRecord:
        record = self._lock(report_id)
        if not can_transition_report(record.status, target):
            raise invalid_transition("report", report_id, record.status, target)
        record.status = target
        return record
