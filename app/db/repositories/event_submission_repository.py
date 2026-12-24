from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models import EventSubmissionRecord
from app.db.repositories.base import BaseRepository, invalid_transition, truncate_error_message
from app.domain.enums import ProcessingStatus
from app.domain.lifecycle import can_transition_processing


class EventSubmissionRepository(BaseRepository[EventSubmissionRecord]):
    """An event submission groups the raw files of one event and tracks their processing."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, EventSubmissionRecord, "event_submission")

    def create(self) -> EventSubmissionRecord:
        return self._add(EventSubmissionRecord(status=ProcessingStatus.PENDING))

    def mark_processing(self, submission_id: UUID) -> EventSubmissionRecord:
        return self._transition(submission_id, ProcessingStatus.PROCESSING)

    def mark_completed(self, submission_id: UUID) -> EventSubmissionRecord:
        return self._transition(submission_id, ProcessingStatus.COMPLETED)

    def mark_failed(
        self, submission_id: UUID, *, error_code: str, error_message: str
    ) -> EventSubmissionRecord:
        return self._transition(
            submission_id,
            ProcessingStatus.FAILED,
            error_code=error_code,
            error_message=truncate_error_message(error_message),
        )

    def _transition(
        self,
        submission_id: UUID,
        target: ProcessingStatus,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> EventSubmissionRecord:
        record = self._lock(submission_id)
        if not can_transition_processing(record.status, target):
            raise invalid_transition("event submission", submission_id, record.status, target)
        record.status = target
        record.error_code = error_code
        record.error_message = error_message
        self.session.flush()
        return record
