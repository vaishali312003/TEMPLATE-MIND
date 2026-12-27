"""File bytes for uploads and generated reports. Database metadata lives in the repositories."""

from app.core.config import Settings
from app.core.errors import ConfigurationError
from app.storage.base import ObjectStorage
from app.storage.local import LocalObjectStorage

__all__ = ["LocalObjectStorage", "ObjectStorage", "create_object_storage"]


def create_object_storage(settings: Settings) -> ObjectStorage:
    """Build the storage backend selected by ``STORAGE_BACKEND``."""
    if settings.storage_backend == "local":
        return LocalObjectStorage(settings.storage_local_path)
    raise ConfigurationError(
        "STORAGE_BACKEND=s3 is not available. Use STORAGE_BACKEND=local.",
        details={"storage_backend": settings.storage_backend},
    )
