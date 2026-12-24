import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.errors import (
    ConfigurationError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    StorageError,
)
from app.storage import create_object_storage
from app.storage.local import LocalObjectStorage


def test_put_get_and_delete_round_trip(tmp_path: Path) -> None:
    storage = LocalObjectStorage(tmp_path / "objects")
    payload = b"\x00\x01docx-bytes"

    storage.put("templates/one.docx", payload)

    assert storage.get("templates/one.docx") == payload
    assert storage.exists("templates/one.docx") is True
    storage.delete("templates/one.docx")
    assert storage.exists("templates/one.docx") is False


def test_put_refuses_to_overwrite(tmp_path: Path) -> None:
    storage = LocalObjectStorage(tmp_path)
    storage.put("a.bin", b"first")

    with pytest.raises(ConflictError) as exc_info:
        storage.put("a.bin", b"second")

    assert exc_info.value.code == "storage_key_in_use"
    assert storage.get("a.bin") == b"first"


def test_missing_object_is_not_found(tmp_path: Path) -> None:
    storage = LocalObjectStorage(tmp_path)

    with pytest.raises(NotFoundError) as exc_info:
        storage.get("missing.bin")
    assert exc_info.value.code == "object_not_found"

    with pytest.raises(NotFoundError):
        storage.delete("missing.bin")
    assert storage.exists("missing.bin") is False


def test_traversal_does_not_write_outside_the_root(tmp_path: Path) -> None:
    root = tmp_path / "root"
    storage = LocalObjectStorage(root)
    outside = tmp_path / "outside.bin"

    with pytest.raises(InvalidInputError) as exc_info:
        storage.put("../outside.bin", b"nope")

    assert exc_info.value.code == "invalid_storage_key"

    assert outside.exists() is False
    assert list(root.rglob("*")) == []


def test_a_symlink_cannot_escape_the_root(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    outside.mkdir()
    root.mkdir()
    link = root / "escape"
    if sys.platform == "win32":
        created = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            check=False,
            capture_output=True,
        )
        if created.returncode != 0:
            pytest.skip("this environment cannot create a directory junction")
    else:
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            pytest.skip("this environment cannot create directory symlinks")

    storage = LocalObjectStorage(root)
    with pytest.raises(StorageError) as exc_info:
        storage.put("escape/secret.bin", b"nope")

    assert exc_info.value.code == "storage_path_escape"
    assert list(outside.iterdir()) == []


def test_factory_builds_local_storage(required_env: dict[str, str], tmp_path: Path) -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, storage_backend="local", storage_local_path=tmp_path / "store"
    )

    storage = create_object_storage(settings)

    assert isinstance(storage, LocalObjectStorage)
    storage.put("ok.bin", b"ok")
    assert storage.get("ok.bin") == b"ok"


def test_factory_rejects_s3_until_it_exists(required_env: dict[str, str]) -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        storage_backend="s3",
        s3_endpoint_url="https://s3.example.com",
        s3_bucket="reports",
        s3_access_key_id="key",
        s3_secret_access_key="secret",
    )

    with pytest.raises(ConfigurationError, match="s3"):
        create_object_storage(settings)
