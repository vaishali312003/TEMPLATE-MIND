"""Secure upload validation tests."""

import asyncio
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.api.uploads import validate_and_store_upload
from app.core.errors import FileTooLargeError, UnsupportedFileTypeError
from app.storage.local import LocalObjectStorage


def test_unsupported_upload_is_rejected(tmp_path: Path) -> None:
    upload = UploadFile(
        file=BytesIO(b"not a document"),
        filename="malware.exe",
        headers=Headers({"content-type": "application/octet-stream"}),
    )

    with pytest.raises(UnsupportedFileTypeError):
        asyncio.run(
            validate_and_store_upload(
                upload,
                allowed_extensions={"docx", "pdf", "xlsx", "csv", "jpg", "jpeg", "png"},
                max_bytes=1024,
                storage=LocalObjectStorage(tmp_path),
                role="event_document",
            )
        )


def test_oversized_upload_is_rejected(tmp_path: Path) -> None:
    upload = UploadFile(
        file=BytesIO(b"x" * 2048),
        filename="event.docx",
        headers=Headers({"content-type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
    )

    with pytest.raises(FileTooLargeError):
        asyncio.run(
            validate_and_store_upload(
                upload,
                allowed_extensions={"docx"},
                max_bytes=1024,
                storage=LocalObjectStorage(tmp_path),
                role="event_document",
            )
        )
