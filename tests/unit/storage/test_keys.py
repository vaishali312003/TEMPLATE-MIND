import pytest

from app.core.errors import InvalidInputError
from app.storage.keys import MAX_STORAGE_KEY_LENGTH, validate_storage_key


def test_ordinary_keys_are_accepted() -> None:
    assert validate_storage_key("templates/report.docx") == "templates/report.docx"
    assert validate_storage_key("a") == "a"


@pytest.mark.parametrize(
    "key",
    [
        "",
        "../secret",
        "/abs/file",
        "a/../b",
        "a/./b",
        "a//b",
        "a\\b",
        "C:/Windows/note",
        "con",
        "CON.txt",
        "folder/aux.jpg",
        "lpt1",
        "a" * (MAX_STORAGE_KEY_LENGTH + 1),
        "has space",
        "semi;colon",
    ],
)
def test_unsafe_keys_are_rejected(key: str) -> None:
    with pytest.raises(InvalidInputError) as exc_info:
        validate_storage_key(key)

    assert exc_info.value.code == "invalid_storage_key"
