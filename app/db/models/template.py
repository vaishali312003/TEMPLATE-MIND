import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, enum_type
from app.domain.enums import DocumentFormat, ProcessingStatus


class TemplateRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A reusable report template. Stored separately from generated reports."""

    __tablename__ = "templates"
    __table_args__ = (
        CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)", name="error_matches_status"
        ),
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_format: Mapped[DocumentFormat] = mapped_column(
        enum_type(DocumentFormat, "document_format"), nullable=False
    )
    file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("uploaded_files.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    status: Mapped[ProcessingStatus] = mapped_column(
        enum_type(ProcessingStatus, "processing_status"),
        nullable=False,
        default=ProcessingStatus.PENDING,
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
