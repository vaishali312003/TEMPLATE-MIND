"""Event submission and four MVP content-type APIs."""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.api.uploads import validate_and_store_upload
from app.core.config import get_settings
from app.db.repositories.event_data_repository import EventDataRepository
from app.db.repositories.event_submission_repository import EventSubmissionRepository
from app.db.repositories.uploaded_file_repository import UploadedFileRepository
from app.domain.enums import FileRole, ProvenanceMethod
from app.domain.event_data import EventData
from app.domain.provenance import SourceReference
from app.modules.content_extraction import (
    AttendanceProcessor,
    EventDetailExtractor,
    FeedbackProcessor,
    ImageProcessor,
)
from app.schemas.api import (
    EventDataResponse,
    EventDetailsRequest,
    SubmissionResponse,
    UploadedFileResponse,
)
from app.storage import create_object_storage

router = APIRouter(prefix="/submissions", tags=["submissions"])


@router.post("", response_model=SubmissionResponse, status_code=201)
async def create_submission(session: Session = Depends(get_db)) -> SubmissionResponse:
    record = EventSubmissionRepository(session).create()
    return SubmissionResponse(id=record.id, status=record.status.value)


@router.post("/{submission_id}/files", response_model=UploadedFileResponse, status_code=201)
async def upload_submission_file(
    submission_id: UUID,
    role: FileRole,
    file: UploadFile,
    session: Session = Depends(get_db),
) -> UploadedFileResponse:
    if role is FileRole.TEMPLATE:
        from app.core.errors import InvalidInputError

        raise InvalidInputError("Template files belong to /templates, not /submissions.", code="invalid_file_role")

    settings = get_settings()
    storage = create_object_storage(settings)
    allowed = set(settings.allowed_event_file_extensions)
    _, key, filename, size, sha256, _data = await validate_and_store_upload(
        file,
        allowed_extensions=allowed,
        max_bytes=settings.max_upload_size_bytes,
        storage=storage,
        role=role.value,
    )
    record = UploadedFileRepository(session).add(
        role=role,
        submission_id=submission_id,
        original_filename=filename,
        extension=Path(filename).suffix.lower().lstrip("."),
        size_bytes=size,
        sha256=sha256,
        storage_key=key,
    )
    return UploadedFileResponse(
        id=record.id,
        role=record.role.value,
        original_filename=record.original_filename,
        extension=record.extension,
        size_bytes=record.size_bytes,
        sha256=record.sha256,
    )


@router.put("/{submission_id}/event-details", response_model=EventDataResponse)
async def set_event_details(
    submission_id: UUID,
    request: EventDetailsRequest,
    session: Session = Depends(get_db),
) -> EventDataResponse:
    existing_record = EventDataRepository(session).get_for_submission(submission_id)
    existing = existing_record.data if existing_record else EventData()
    payload = dict(request.details)
    source = SourceReference(method=ProvenanceMethod.USER_EDIT)
    extracted = EventDetailExtractor().extract_json(payload, source=source)

    merged = existing.model_copy(deep=True)
    merged.details.update(extracted.details)
    record = EventDataRepository(session).upsert(submission_id=submission_id, data=merged)
    return EventDataResponse(submission_id=submission_id, data=record.data)


@router.post("/{submission_id}/attendance/{file_id}", response_model=EventDataResponse)
async def process_attendance(
    submission_id: UUID,
    file_id: UUID,
    present_column: str | None = None,
    session: Session = Depends(get_db),
) -> EventDataResponse:
    uploaded = UploadedFileRepository(session).require(file_id)
    if uploaded.submission_id != submission_id or uploaded.role is not FileRole.ATTENDANCE:
        from app.core.errors import InvalidInputError

        raise InvalidInputError("The attendance file does not belong to this submission.", code="invalid_attendance_file")
    storage = create_object_storage(get_settings())
    data = storage.get(uploaded.storage_key)
    with TemporaryDirectory(prefix="template-mind-") as directory:
        path = Path(directory) / f"attendance.{uploaded.extension}"
        path.write_bytes(data)
        attendance = AttendanceProcessor().process(path, file_id, present_column)

    existing_record = EventDataRepository(session).get_for_submission(submission_id)
    existing = existing_record.data.model_copy(deep=True) if existing_record else EventData()
    existing.attendance = attendance
    record = EventDataRepository(session).upsert(submission_id=submission_id, data=existing)
    return EventDataResponse(submission_id=submission_id, data=record.data)


@router.post("/{submission_id}/feedback/{file_id}", response_model=EventDataResponse)
async def process_feedback(
    submission_id: UUID,
    file_id: UUID,
    session: Session = Depends(get_db),
) -> EventDataResponse:
    uploaded = UploadedFileRepository(session).require(file_id)
    if uploaded.submission_id != submission_id or uploaded.role is not FileRole.FEEDBACK:
        from app.core.errors import InvalidInputError

        raise InvalidInputError("The feedback file does not belong to this submission.", code="invalid_feedback_file")
    storage = create_object_storage(get_settings())
    data = storage.get(uploaded.storage_key)
    with TemporaryDirectory(prefix="template-mind-") as directory:
        path = Path(directory) / f"feedback.{uploaded.extension}"
        path.write_bytes(data)
        feedback = FeedbackProcessor().process(path, file_id)

    existing_record = EventDataRepository(session).get_for_submission(submission_id)
    existing = existing_record.data.model_copy(deep=True) if existing_record else EventData()
    existing.feedback = feedback
    record = EventDataRepository(session).upsert(submission_id=submission_id, data=existing)
    return EventDataResponse(submission_id=submission_id, data=record.data)


@router.post("/{submission_id}/images", response_model=EventDataResponse)
async def process_images(
    submission_id: UUID,
    files: list[UploadFile],
    session: Session = Depends(get_db),
) -> EventDataResponse:
    settings = get_settings()
    storage = create_object_storage(settings)
    uploaded_images: list[tuple[UUID, bytes, str]] = []
    for upload in files:
        file_id, key, filename, size, sha256, data = await validate_and_store_upload(
            upload,
            allowed_extensions={"jpg", "jpeg", "png"},
            max_bytes=settings.max_upload_size_bytes,
            storage=storage,
            role="image",
        )
        UploadedFileRepository(session).add(
            role=FileRole.IMAGE,
            submission_id=submission_id,
            original_filename=filename,
            extension=Path(filename).suffix.lower().lstrip("."),
            size_bytes=size,
            sha256=sha256,
            storage_key=key,
        )
        uploaded_images.append((file_id, data, filename))

    images = ImageProcessor(storage).process(uploaded_images)
    existing_record = EventDataRepository(session).get_for_submission(submission_id)
    existing = existing_record.data.model_copy(deep=True) if existing_record else EventData()
    existing.images = images
    record = EventDataRepository(session).upsert(submission_id=submission_id, data=existing)
    return EventDataResponse(submission_id=submission_id, data=record.data)
