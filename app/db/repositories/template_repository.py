from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.db.models import TemplateRecord, UploadedFileRecord
from app.db.repositories.base import (
    DEFAULT_PAGE_SIZE,
    BaseRepository,
    invalid_transition,
    truncate_error_message,
    validate_page,
)
from app.domain.enums import DocumentFormat, FileRole, ProcessingStatus
from app.domain.lifecycle import can_transition_processing


class TemplateRepository(BaseRepository[TemplateRecord]):
    """Reusable report templates, stored separately from generated reports."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, TemplateRecord, "template")

    def create(self, *, name: str, source_format: DocumentFormat, file_id: UUID) -> TemplateRecord:
        uploaded = self.session.get(UploadedFileRecord, file_id)
        if uploaded is None:
            raise NotFoundError(
                "The template file does not exist.",
                code="file_not_found",
                details={"id": str(file_id)},
            )
        if uploaded.role is not FileRole.TEMPLATE:
            raise InvalidInputError(
                "A template must be created from a file whose role is 'template'.",
                code="invalid_template_file",
                details={"file_id": str(file_id), "role": str(uploaded.role)},
            )
        if uploaded.extension.lstrip(".").lower() != source_format.value:
            raise InvalidInputError(
                "The template format does not match the uploaded file.",
                code="template_format_mismatch",
                details={
                    "file_id": str(file_id),
                    "extension": uploaded.extension,
                    "source_format": str(source_format),
                },
            )
        record = TemplateRecord(
            name=name,
            source_format=source_format,
            file_id=file_id,
            status=ProcessingStatus.PENDING,
        )
        return self._add(
            record,
            on_unique=ConflictError(
                "This file is already used by another template.",
                code="template_file_in_use",
                details={"file_id": str(file_id)},
            ),
            on_foreign_key=NotFoundError(
                "The template file does not exist.",
                code="file_not_found",
                details={"id": str(file_id)},
            ),
        )

    def list_recent(
        self, *, limit: int = DEFAULT_PAGE_SIZE, offset: int = 0
    ) -> list[TemplateRecord]:
        """Templates, newest first."""
        validate_page(limit, offset)
        stmt = (
            select(TemplateRecord)
            .order_by(TemplateRecord.created_at.desc(), TemplateRecord.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(stmt))

    def mark_processing(self, template_id: UUID) -> TemplateRecord:
        return self._transition(template_id, ProcessingStatus.PROCESSING)

    def mark_completed(self, template_id: UUID) -> TemplateRecord:
        return self._transition(template_id, ProcessingStatus.COMPLETED)

    def mark_failed(
        self, template_id: UUID, *, error_code: str, error_message: str
    ) -> TemplateRecord:
        return self._transition(
            template_id,
            ProcessingStatus.FAILED,
            error_code=error_code,
            error_message=truncate_error_message(error_message),
        )

    def _transition(
        self,
        template_id: UUID,
        target: ProcessingStatus,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> TemplateRecord:
        record = self._lock(template_id)
        if not can_transition_processing(record.status, target):
            raise invalid_transition("template", template_id, record.status, target)
        record.status = target
        record.error_code = error_code
        record.error_message = error_message
        self.session.flush()
        return record
