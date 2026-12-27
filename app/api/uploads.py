"""Secure uploaded-file validation and storage helpers."""

import hashlib
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import UploadFile

from app.core.errors import FileTooLargeError, UnsupportedFileTypeError
from app.storage.base import ObjectStorage


async def validate_and_store_upload(
    upload: UploadFile,
    *,
    allowed_extensions: set[str],
    max_bytes: int,
    storage: ObjectStorage,
    role: str,
) -> tuple[UUID, str, str, int, str, bytes]:
    filename = Path(upload.filename or "upload").name
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension not in allowed_extensions:
        raise UnsupportedFileTypeError(
            f"Unsupported file type '.{extension}'.",
            details={"extension": extension, "allowed": sorted(allowed_extensions)},
        )

    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise FileTooLargeError(
            "The uploaded file exceeds the configured size limit.",
            details={"size_bytes": len(data), "max_bytes": max_bytes},
        )

    file_id = uuid4()
    sha256 = hashlib.sha256(data).hexdigest()
    key = f"uploads/{role}/{file_id}.{extension}"
    storage.put(key, data)
    return file_id, key, filename, len(data), sha256, data
