"""Storage keys.

A key is an opaque relative path chosen by the application. It is never built from an
uploaded filename. The same rules apply to every backend so a key that is safe on the local
disk is also safe to use as an object name.
"""

import re

from app.core.errors import InvalidInputError

# Matches the ``storage_key`` column (String(512)).
MAX_STORAGE_KEY_LENGTH = 512

_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")

# Windows rejects these device names even when an extension is appended (``CON.txt``).
_RESERVED_NAMES = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{n}" for n in range(1, 10)),
        *(f"lpt{n}" for n in range(1, 10)),
    }
)


def validate_storage_key(key: str) -> str:
    """Return ``key`` when it is safe to use, otherwise raise ``InvalidInputError``."""
    if (
        not isinstance(key, str)
        or len(key) > MAX_STORAGE_KEY_LENGTH
        or _KEY_PATTERN.fullmatch(key) is None
    ):
        raise _invalid(key)

    for segment in key.split("/"):
        if segment in {"", ".", ".."} or _is_reserved(segment):
            raise _invalid(key)
    return key


def _is_reserved(segment: str) -> bool:
    stem = segment.split(".", 1)[0]
    return stem.casefold() in _RESERVED_NAMES


def _invalid(key: object) -> InvalidInputError:
    return InvalidInputError(
        "The storage key must be a relative path of letters, digits, '.', '_' and '-'.",
        code="invalid_storage_key",
        details={"storage_key": key if isinstance(key, str) and len(key) <= 128 else "<rejected>"},
    )
