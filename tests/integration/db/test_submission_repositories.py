from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import InvalidStateError, NotFoundError
from app.db.models import EventDataRecord
from app.db.repositories import EventDataRepository, EventSubmissionRepository
from app.domain.enums import ProcessingStatus
from app.domain.event_data import EventData

pytestmark = pytest.mark.integration


# -------------------------------------------------------------------- event submissions


def test_a_new_submission_is_pending(submissions: EventSubmissionRepository) -> None:
    submission = submissions.create()

    assert submission.status is ProcessingStatus.PENDING
    assert submission.error_code is None
    assert submissions.get(submission.id) is submission


def test_processing_lifecycle(submissions: EventSubmissionRepository) -> None:
    submission = submissions.create()

    assert submissions.mark_processing(submission.id).status is ProcessingStatus.PROCESSING
    assert submissions.mark_completed(submission.id).status is ProcessingStatus.COMPLETED


def test_failure_is_recorded_with_its_error(submissions: EventSubmissionRepository) -> None:
    submission = submissions.create()
    submissions.mark_processing(submission.id)

    failed = submissions.mark_failed(
        submission.id, error_code="unprocessable_content", error_message="The sheet is empty."
    )

    assert failed.status is ProcessingStatus.FAILED
    assert failed.error_code == "unprocessable_content"
    assert failed.error_message == "The sheet is empty."


def test_a_retry_clears_the_previous_error(submissions: EventSubmissionRepository) -> None:
    submission = submissions.create()
    submissions.mark_processing(submission.id)
    submissions.mark_failed(submission.id, error_code="ocr_error", error_message="OCR failed.")

    retried = submissions.mark_processing(submission.id)

    assert retried.status is ProcessingStatus.PROCESSING
    assert retried.error_code is None
    assert retried.error_message is None


def test_very_long_error_messages_are_truncated_not_rejected(
    session: Session, submissions: EventSubmissionRepository
) -> None:
    submission = submissions.create()
    submissions.mark_processing(submission.id)

    submissions.mark_failed(submission.id, error_code="llm_error", error_message="x" * 5000)
    session.expire_all()

    message = submissions.require(submission.id).error_message
    assert message is not None
    assert len(message) == 1000
    assert message.endswith("...")


def test_invalid_transitions_are_rejected(submissions: EventSubmissionRepository) -> None:
    submission = submissions.create()

    with pytest.raises(InvalidStateError) as exc_info:
        submissions.mark_completed(submission.id)

    assert exc_info.value.details["current"] == "pending"
    assert exc_info.value.details["target"] == "completed"
    submissions.mark_processing(submission.id)
    submissions.mark_completed(submission.id)
    with pytest.raises(InvalidStateError):
        submissions.mark_failed(submission.id, error_code="x", error_message="y")


def test_unknown_submissions_are_not_found(submissions: EventSubmissionRepository) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        submissions.mark_processing(uuid4())

    assert exc_info.value.code == "event_submission_not_found"


# ------------------------------------------------------------------------- event data


def test_upsert_creates_and_then_replaces_the_event_data(
    session: Session,
    submissions: EventSubmissionRepository,
    event_data_records: EventDataRepository,
    sample_event_data: EventData,
) -> None:
    submission = submissions.create()
    created = event_data_records.upsert(submission_id=submission.id, data=sample_event_data)

    replacement = EventData()
    replaced = event_data_records.upsert(submission_id=submission.id, data=replacement)
    session.expire_all()

    assert replaced.id == created.id
    assert event_data_records.require_for_submission(submission.id).data == replacement
    row_count = session.scalar(
        select(func.count())
        .select_from(EventDataRecord)
        .where(EventDataRecord.submission_id == submission.id)
    )
    assert row_count == 1


def test_event_data_round_trips(
    session: Session,
    submissions: EventSubmissionRepository,
    event_data_records: EventDataRepository,
    sample_event_data: EventData,
) -> None:
    submission = submissions.create()
    event_data_records.upsert(submission_id=submission.id, data=sample_event_data)
    session.expire_all()

    loaded = event_data_records.get_for_submission(submission.id)

    assert loaded is not None
    assert loaded.data == sample_event_data


def test_upserting_identical_data_still_refreshes_updated_at(
    session: Session,
    submissions: EventSubmissionRepository,
    event_data_records: EventDataRepository,
    sample_event_data: EventData,
) -> None:
    submission = submissions.create()
    record = event_data_records.upsert(submission_id=submission.id, data=sample_event_data)
    past = datetime(2000, 1, 1, tzinfo=UTC)
    session.execute(
        update(EventDataRecord).where(EventDataRecord.id == record.id).values(updated_at=past)
    )
    session.expire_all()

    event_data_records.upsert(submission_id=submission.id, data=sample_event_data)
    session.expire_all()

    assert event_data_records.require_for_submission(submission.id).updated_at > past


def test_upsert_for_an_unknown_submission_is_not_found(
    submissions: EventSubmissionRepository,
    event_data_records: EventDataRepository,
    sample_event_data: EventData,
) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        event_data_records.upsert(submission_id=uuid4(), data=sample_event_data)

    assert exc_info.value.code == "submission_not_found"
    assert submissions.create().id is not None


def test_missing_event_data(
    submissions: EventSubmissionRepository, event_data_records: EventDataRepository
) -> None:
    submission = submissions.create()

    assert event_data_records.get_for_submission(submission.id) is None
    with pytest.raises(NotFoundError) as exc_info:
        event_data_records.require_for_submission(submission.id)
    assert exc_info.value.code == "event_data_not_found"
