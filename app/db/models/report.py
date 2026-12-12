import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PydanticJSON, TimestampMixin, UUIDPrimaryKeyMixin, enum_type
from app.domain.enums import ReportStatus
from app.domain.event_data import EventData
from app.domain.mapping import MappingResult
from app.domain.validation import ValidationReport


class ReportRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A generated report: the mapping, the editable Event Data snapshot and the output files.

    ``event_data`` is the report's own copy of the submission's Event Data. User corrections made
    during review change this copy only. Output files are referenced by storage key.
    """

    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)", name="error_matches_status"
        ),
        CheckConstraint(
            "exported_at IS NULL OR approved_at IS NOT NULL", name="exported_requires_approval"
        ),
        CheckConstraint("generation_duration_ms >= 0", name="duration_non_negative"),
    )

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("templates.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    template_schema_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("template_schemas.id", ondelete="RESTRICT"), nullable=False
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("event_submissions.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    status: Mapped[ReportStatus] = mapped_column(
        enum_type(ReportStatus, "report_status"),
        nullable=False,
        default=ReportStatus.GENERATING,
    )
    mapping: Mapped[MappingResult | None] = mapped_column(PydanticJSON(MappingResult))
    event_data: Mapped[EventData | None] = mapped_column(PydanticJSON(EventData))
    validation: Mapped[ValidationReport | None] = mapped_column(PydanticJSON(ValidationReport))
    draft_docx_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    draft_pdf_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    final_docx_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    final_pdf_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    exported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    generation_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
