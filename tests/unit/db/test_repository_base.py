from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.errors import ConflictError, InvalidInputError, InvalidStateError, NotFoundError
from app.db.repositories.base import (
    DEFAULT_PAGE_SIZE,
    ERROR_MESSAGE_MAX_LENGTH,
    FOREIGN_KEY_VIOLATION,
    MAX_PAGE_SIZE,
    UNIQUE_VIOLATION,
    invalid_transition,
    translate_integrity_error,
    truncate_error_message,
    validate_page,
)
from app.domain.enums import ProcessingStatus


class FakeDriverError(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__("driver error")
        self.sqlstate = sqlstate


def integrity_error(sqlstate: str) -> IntegrityError:
    return IntegrityError("INSERT ...", {}, FakeDriverError(sqlstate))


# --------------------------------------------------------------------- error messages


def test_short_messages_are_kept() -> None:
    assert truncate_error_message("The file could not be parsed.") == (
        "The file could not be parsed."
    )


def test_a_message_of_exactly_the_maximum_length_is_kept() -> None:
    message = "x" * ERROR_MESSAGE_MAX_LENGTH

    assert truncate_error_message(message) == message


def test_longer_messages_are_cut_to_the_column_size() -> None:
    result = truncate_error_message("x" * 5000)

    assert len(result) == ERROR_MESSAGE_MAX_LENGTH
    assert result.endswith("...")


# ----------------------------------------------------------------------- pagination


@pytest.mark.parametrize(("limit", "offset"), [(1, 0), (DEFAULT_PAGE_SIZE, 10), (MAX_PAGE_SIZE, 0)])
def test_valid_pages_are_accepted(limit: int, offset: int) -> None:
    validate_page(limit, offset)


@pytest.mark.parametrize(("limit", "offset"), [(0, 0), (-1, 0), (MAX_PAGE_SIZE + 1, 0), (10, -1)])
def test_invalid_pages_are_rejected(limit: int, offset: int) -> None:
    with pytest.raises(InvalidInputError) as exc_info:
        validate_page(limit, offset)

    assert exc_info.value.code == "invalid_pagination"
    assert exc_info.value.details == {"limit": limit, "offset": offset}


# ---------------------------------------------------------------------- transitions


def test_invalid_transition_describes_the_attempt() -> None:
    record_id = uuid4()

    error = invalid_transition(
        "template", record_id, ProcessingStatus.PENDING, ProcessingStatus.COMPLETED
    )

    assert isinstance(error, InvalidStateError)
    assert error.code == "invalid_state"
    assert "'pending'" in error.message
    assert "'completed'" in error.message
    assert error.details == {"id": str(record_id), "current": "pending", "target": "completed"}


# --------------------------------------------------------------- constraint violations


def test_unique_violation_maps_to_the_unique_error() -> None:
    on_unique = ConflictError("duplicate")
    on_foreign_key = NotFoundError("missing")

    result = translate_integrity_error(
        integrity_error(UNIQUE_VIOLATION), on_unique=on_unique, on_foreign_key=on_foreign_key
    )

    assert result is on_unique


def test_foreign_key_violation_maps_to_the_foreign_key_error() -> None:
    on_unique = ConflictError("duplicate")
    on_foreign_key = NotFoundError("missing")

    result = translate_integrity_error(
        integrity_error(FOREIGN_KEY_VIOLATION), on_unique=on_unique, on_foreign_key=on_foreign_key
    )

    assert result is on_foreign_key


def test_unexpected_violations_are_not_translated() -> None:
    check_violation = integrity_error("23514")

    assert (
        translate_integrity_error(
            check_violation,
            on_unique=ConflictError("duplicate"),
            on_foreign_key=NotFoundError("missing"),
        )
        is None
    )


def test_violations_the_caller_did_not_expect_are_not_translated() -> None:
    assert translate_integrity_error(integrity_error(UNIQUE_VIOLATION)) is None
    assert translate_integrity_error(integrity_error(FOREIGN_KEY_VIOLATION)) is None


def test_errors_without_a_sqlstate_are_not_translated() -> None:
    error = IntegrityError("INSERT ...", {}, Exception("plain error"))

    assert translate_integrity_error(error, on_unique=ConflictError("duplicate")) is None
