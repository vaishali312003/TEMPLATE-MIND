from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, enum_type
from app.domain.enums import ProcessingStatus


class EventSubmissionRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Groups the raw files of one event and tracks the content-processing run."""

    __tablename__ = "event_submissions"
    __table_args__ = (
        CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)", name="error_matches_status"
        ),
    )

    status: Mapped[ProcessingStatus] = mapped_column(
        enum_type(ProcessingStatus, "processing_status"),
        nullable=False,
        default=ProcessingStatus.PENDING,
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
