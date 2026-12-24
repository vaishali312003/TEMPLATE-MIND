from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import ConflictError, NotFoundError
from app.db.models import EventDataRecord
from app.db.repositories.base import BaseRepository
from app.domain.event_data import EventData


class EventDataRepository(BaseRepository[EventDataRecord]):
    """The structured Event Data of a submission (at most one record per submission)."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, EventDataRecord, "event_data")

    def get_for_submission(self, submission_id: UUID) -> EventDataRecord | None:
        stmt = select(EventDataRecord).where(EventDataRecord.submission_id == submission_id)
        return self.session.scalars(stmt).one_or_none()

    def require_for_submission(self, submission_id: UUID) -> EventDataRecord:
        record = self.get_for_submission(submission_id)
        if record is None:
            raise NotFoundError(
                "The submission has no Event Data yet.",
                code="event_data_not_found",
                details={"submission_id": str(submission_id)},
            )
        return record

    def upsert(self, *, submission_id: UUID, data: EventData) -> EventDataRecord:
        """Create the submission's Event Data, or replace it if it already exists."""
        stmt = (
            select(EventDataRecord)
            .where(EventDataRecord.submission_id == submission_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        existing = self.session.scalars(stmt).one_or_none()
        if existing is not None:
            existing.data = data
            # Guarantees the UPDATE (and the refreshed updated_at) even when the new value
            # equals the loaded one or the loaded model was mutated in place by the caller.
            flag_modified(existing, "data")
            self.session.flush()
            return existing
        return self._add(
            EventDataRecord(submission_id=submission_id, data=data),
            on_unique=ConflictError(
                "Event Data for this submission was stored at the same time by another request.",
                code="event_data_conflict",
                details={"submission_id": str(submission_id)},
            ),
            on_foreign_key=NotFoundError(
                "The event submission does not exist.",
                code="submission_not_found",
                details={"id": str(submission_id)},
            ),
        )
