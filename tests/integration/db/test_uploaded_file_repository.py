from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.db.models import EventSubmissionRecord, UploadedFileRecord
from app.db.repositories import EventSubmissionRepository, UploadedFileRepository
from app.domain.enums import FileRole

pytestmark = pytest.mark.integration

SHA256 = "a" * 64


def add_event_file(
    files: UploadedFileRepository, submission: EventSubmissionRecord, **overrides: object
) -> UploadedFileRecord:
    values: dict[str, object] = {
        "role": FileRole.IMAGE,
        "original_filename": "photo.jpg",
        "extension": "jpg",
        "size_bytes": 2048,
        "sha256": SHA256,
        "storage_key": f"submissions/{uuid4()}/photo.jpg",
    }
    values.update(overrides)
    return files.add(submission_id=submission.id, **values)


def test_add_stores_every_field(
    session: Session, files: UploadedFileRepository, submissions: EventSubmissionRepository
) -> None:
    submission = submissions.create()
    created = add_event_file(
        files,
        submission,
        role=FileRole.ATTENDANCE,
        original_filename="attendance.xlsx",
        extension="xlsx",
        size_bytes=4096,
        storage_key="submissions/s1/attendance.xlsx",
    )
    session.expire_all()

    loaded = files.require(created.id)

    assert loaded.role is FileRole.ATTENDANCE
    assert loaded.submission_id == submission.id
    assert loaded.original_filename == "attendance.xlsx"
    assert loaded.extension == "xlsx"
    assert loaded.size_bytes == 4096
    assert loaded.sha256 == SHA256
    assert loaded.storage_key == "submissions/s1/attendance.xlsx"
    assert loaded.created_at.tzinfo is not None


def test_template_files_have_no_submission(files: UploadedFileRepository) -> None:
    record = files.add(
        role=FileRole.TEMPLATE,
        submission_id=None,
        original_filename="template.docx",
        extension="docx",
        size_bytes=10,
        sha256=SHA256,
        storage_key=f"templates/{uuid4()}.docx",
    )

    assert record.submission_id is None


def test_a_template_file_cannot_belong_to_a_submission(
    files: UploadedFileRepository, submissions: EventSubmissionRepository
) -> None:
    submission = submissions.create()

    with pytest.raises(InvalidInputError) as exc_info:
        add_event_file(files, submission, role=FileRole.TEMPLATE)

    assert exc_info.value.code == "invalid_file_owner"


@pytest.mark.parametrize(
    "role", [FileRole.EVENT_DOCUMENT, FileRole.ATTENDANCE, FileRole.FEEDBACK, FileRole.IMAGE]
)
def test_event_files_need_a_submission(files: UploadedFileRepository, role: FileRole) -> None:
    with pytest.raises(InvalidInputError) as exc_info:
        files.add(
            role=role,
            submission_id=None,
            original_filename="file.bin",
            extension="bin",
            size_bytes=1,
            sha256=SHA256,
            storage_key=f"submissions/{uuid4()}/file.bin",
        )

    assert exc_info.value.code == "invalid_file_owner"


def test_a_duplicate_storage_key_is_a_conflict_and_the_session_stays_usable(
    files: UploadedFileRepository, submissions: EventSubmissionRepository
) -> None:
    submission = submissions.create()
    first = add_event_file(files, submission, storage_key="submissions/s1/a.jpg")

    with pytest.raises(ConflictError) as exc_info:
        add_event_file(files, submission, storage_key="submissions/s1/a.jpg")
    second = add_event_file(files, submission, storage_key="submissions/s1/b.jpg")

    assert exc_info.value.code == "storage_key_in_use"
    assert files.get(first.id) is not None
    assert files.get(second.id) is not None


def test_an_unknown_submission_is_not_found_and_the_session_stays_usable(
    files: UploadedFileRepository, submissions: EventSubmissionRepository
) -> None:
    with pytest.raises(NotFoundError) as exc_info:
        files.add(
            role=FileRole.IMAGE,
            submission_id=uuid4(),
            original_filename="photo.jpg",
            extension="jpg",
            size_bytes=1,
            sha256=SHA256,
            storage_key=f"submissions/{uuid4()}/photo.jpg",
        )

    assert exc_info.value.code == "submission_not_found"
    assert submissions.create().id is not None


def test_require_reports_a_missing_file(files: UploadedFileRepository) -> None:
    missing_id = uuid4()

    with pytest.raises(NotFoundError) as exc_info:
        files.require(missing_id)

    assert exc_info.value.code == "uploaded_file_not_found"
    assert exc_info.value.details == {"id": str(missing_id)}
    assert files.get(missing_id) is None


def test_list_for_submission_filters_by_submission_and_role(
    files: UploadedFileRepository, submissions: EventSubmissionRepository
) -> None:
    first, second = submissions.create(), submissions.create()
    image_a = add_event_file(files, first)
    image_b = add_event_file(files, first)
    sheet = add_event_file(
        files, first, role=FileRole.ATTENDANCE, extension="xlsx", original_filename="a.xlsx"
    )
    add_event_file(files, second)

    assert {f.id for f in files.list_for_submission(first.id)} == {
        image_a.id,
        image_b.id,
        sheet.id,
    }
    assert {f.id for f in files.list_for_submission(first.id, role=FileRole.IMAGE)} == {
        image_a.id,
        image_b.id,
    }
    assert files.list_for_submission(uuid4()) == []


def test_files_are_listed_oldest_first(
    session: Session, files: UploadedFileRepository, submissions: EventSubmissionRepository
) -> None:
    submission = submissions.create()
    newer = add_event_file(files, submission)
    older = add_event_file(files, submission)
    for record, year in ((older, 2020), (newer, 2021)):
        session.execute(
            update(UploadedFileRecord)
            .where(UploadedFileRecord.id == record.id)
            .values(created_at=datetime(year, 1, 1, tzinfo=UTC))
        )
    session.expire_all()

    assert [f.id for f in files.list_for_submission(submission.id)] == [older.id, newer.id]
