import uuid

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin, enum_type
from app.domain.enums import FileRole


class UploadedFileRecord(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Metadata of a stored upload. The bytes live in storage under ``storage_key``.

    A template file has no owner; every other file belongs to an event submission.
    ``original_filename`` is untrusted and for display only: it is never used to build a path.
    """

    __tablename__ = "uploaded_files"
    __table_args__ = (
        CheckConstraint("size_bytes >= 0", name="size_non_negative"),
        CheckConstraint("char_length(sha256) = 64", name="sha256_length"),
        CheckConstraint("(role = 'template') = (submission_id IS NULL)", name="role_matches_owner"),
    )

    role: Mapped[FileRole] = mapped_column(enum_type(FileRole, "file_role"), nullable=False)
    submission_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("event_submissions.id", ondelete="CASCADE"), index=True, nullable=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(16), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
