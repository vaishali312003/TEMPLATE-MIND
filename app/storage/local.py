"""Local-disk object storage.

Every object lives under a configured root. Keys are validated and the resolved path is checked
again so a symlink inside the root cannot point an operation outside it.
"""

import logging
import os
from pathlib import Path

from app.core.errors import ConflictError, NotFoundError, StorageError
from app.storage.keys import validate_storage_key

logger = logging.getLogger(__name__)


class LocalObjectStorage:
    def __init__(self, root: Path) -> None:
        self.root = root
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            logger.error(
                "local storage root could not be created",
                extra={"error_type": type(error).__name__},
            )
            raise StorageError(
                "The local storage directory could not be created.",
                details={"path": str(root)},
            ) from error

    def put(self, key: str, data: bytes) -> None:
        path = self._path_for(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise ConflictError(
                "An object with this storage key already exists.",
                code="storage_key_in_use",
                details={"storage_key": key},
            ) from None
        except OSError as error:
            raise self._io_error("The file could not be stored.", key, error) from error

        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as error:
            path.unlink(missing_ok=True)
            raise self._io_error("The file could not be stored.", key, error) from error

    def get(self, key: str) -> bytes:
        path = self._path_for(key)
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise self._missing(key) from None
        except OSError as error:
            raise self._io_error("The file could not be read.", key, error) from error

    def delete(self, key: str) -> None:
        path = self._path_for(key)
        try:
            path.unlink()
        except FileNotFoundError:
            raise self._missing(key) from None
        except OSError as error:
            raise self._io_error("The file could not be deleted.", key, error) from error

    def exists(self, key: str) -> bool:
        return self._path_for(key).is_file()

    def _path_for(self, key: str) -> Path:
        safe_key = validate_storage_key(key)
        root = self.root.resolve()
        candidate = (root / safe_key).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            raise StorageError(
                "The storage key escapes the storage root.",
                code="storage_path_escape",
                details={"storage_key": safe_key},
            ) from None
        return candidate

    @staticmethod
    def _missing(key: str) -> NotFoundError:
        return NotFoundError(
            "The stored object was not found.",
            code="object_not_found",
            details={"storage_key": key},
        )

    @staticmethod
    def _io_error(message: str, key: str, error: OSError) -> StorageError:
        logger.error(
            "local storage operation failed",
            extra={"error_type": type(error).__name__, "storage_key": key},
        )
        return StorageError(message, details={"storage_key": key})
