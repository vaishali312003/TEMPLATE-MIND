"""Object storage used for uploads and generated reports.

Implementations store bytes under a key. They do not interpret file formats and they do not
record database metadata.
"""

from typing import Protocol


class ObjectStorage(Protocol):
    def put(self, key: str, data: bytes) -> None:
        """Store ``data`` at ``key``. Raise if the key is already used."""

    def get(self, key: str) -> bytes:
        """Return the bytes stored at ``key``."""

    def delete(self, key: str) -> None:
        """Remove the object at ``key``."""

    def exists(self, key: str) -> bool:
        """True when an object is stored at ``key``."""
