from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.db.models import UploadedFileRecord
from app.db.repositories.base import BaseRepository
from app.domain.enums import FileRole
from app.storage.keys import validate_storage_key


class UploadedFileRepository(BaseRepository[UploadedFileRecord]):
    """Metadata of stored uploads. The file bytes live in storage under ``storage_key``."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, UploadedFileRecord, "uploaded_file")

    def add(
        self,
        *,
        role: FileRole,
        submission_id: UUID | None,
        original_filename: str,
        extension: str,
        size_bytes: int,
        sha256: str,
        storage_key: str,
    ) -> UploadedFileRecord:
        validate_storage_key(storage_key)
        if (role is FileRole.TEMPLATE) != (submission_id is None):
            raise InvalidInputError(
                "Template files must not belong to a submission, and every other file must.",
                code="invalid_file_owner",
                details={"role": str(role)},
            )
        record = UploadedFileRecord(
            role=role,
            submission_id=submission_id,
            original_filename=original_filename,
            extension=extension,
            size_bytes=size_bytes,
            sha256=sha256,
            storage_key=storage_key,
        )
        return self._add(
            record,
            on_unique=ConflictError(
                "A file with this storage key already exists.",
                code="storage_key_in_use",
                details={"storage_key": storage_key},
            ),
            on_foreign_key=NotFoundError(
                "The event submission does not exist.",
                code="submission_not_found",
                details={"id": str(submission_id)},
            ),
        )

    def list_for_submission(
        self, submission_id: UUID, *, role: FileRole | None = None
    ) -> list[UploadedFileRecord]:
        """Files of a submission, oldest first; optionally only one role."""
        stmt = select(UploadedFileRecord).where(UploadedFileRecord.submission_id == submission_id)
        if role is not None:
            stmt = stmt.where(UploadedFileRecord.role == role)
        stmt = stmt.order_by(UploadedFileRecord.created_at, UploadedFileRecord.id)
        return list(self.session.scalars(stmt))
