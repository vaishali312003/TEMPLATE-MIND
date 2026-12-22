import uuid

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PydanticJSON, TimestampMixin, UUIDPrimaryKeyMixin
from app.domain.event_data import EventData


class EventDataRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The structured Event Data produced from a submission's raw files (one per submission)."""

    __tablename__ = "event_data"

    submission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("event_submissions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    data: Mapped[EventData] = mapped_column(PydanticJSON(EventData), nullable=False)
