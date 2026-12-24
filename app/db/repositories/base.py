"""Shared building blocks for repositories.

Rules every repository follows

* A repository receives the ``Session`` of the current unit of work and never commits or rolls
  back; ``session_scope`` owns the transaction.
* Methods return ORM records. Records are plain data holders (there are no relationships), so
  pipelines map them to and from domain models; modules never see them.
* JSON columns hold validated domain models. Always assign a new or copied model: changes made
  by mutating a loaded model in place are not detected by SQLAlchemy. Methods that rewrite an
  existing JSON column mark it as modified explicitly.
* Status changes lock the row (``SELECT ... FOR UPDATE``) and check the allowed lifecycle in
  ``app.domain.lifecycle``, so two concurrent requests cannot both succeed.
* Inserts that can violate a constraint run in a savepoint: the violation becomes a meaningful
  application error and the surrounding unit of work stays usable.
"""

from collections.abc import Sequence
from typing import Generic, TypeVar
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, InvalidInputError, InvalidStateError, NotFoundError
from app.db.base import Base

UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200

# Matches the String(1000) ``error_message`` columns.
ERROR_MESSAGE_MAX_LENGTH = 1000
_TRUNCATION_SUFFIX = "..."

RecordT = TypeVar("RecordT", bound=Base)


def truncate_error_message(message: str) -> str:
    """Shorten a message to fit its column, so recording a failure can never fail itself."""
    if len(message) <= ERROR_MESSAGE_MAX_LENGTH:
        return message
    return message[: ERROR_MESSAGE_MAX_LENGTH - len(_TRUNCATION_SUFFIX)] + _TRUNCATION_SUFFIX


def validate_page(limit: int, offset: int) -> None:
    if limit < 1 or limit > MAX_PAGE_SIZE or offset < 0:
        raise InvalidInputError(
            f"limit must be between 1 and {MAX_PAGE_SIZE}, and offset must not be negative.",
            code="invalid_pagination",
            details={"limit": limit, "offset": offset},
        )


def invalid_transition(kind: str, record_id: UUID, current: str, target: str) -> InvalidStateError:
    return InvalidStateError(
        f"The {kind} cannot move from '{current}' to '{target}'.",
        details={"id": str(record_id), "current": str(current), "target": str(target)},
    )


def translate_integrity_error(
    error: IntegrityError,
    *,
    on_unique: AppError | None = None,
    on_foreign_key: AppError | None = None,
) -> AppError | None:
    """Return the application error matching a constraint violation, or ``None`` if the
    violation is not one the caller expects (it should then propagate unchanged)."""
    sqlstate = getattr(error.orig, "sqlstate", None)
    if sqlstate == UNIQUE_VIOLATION:
        return on_unique
    if sqlstate == FOREIGN_KEY_VIOLATION:
        return on_foreign_key
    return None


# PEP 695 type parameters need Python 3.12; this project supports 3.11.
class BaseRepository(Generic[RecordT]):
    def __init__(self, session: Session, model: type[RecordT], name: str) -> None:
        self.session = session
        self._model = model
        self._name = name

    def get(self, record_id: UUID) -> RecordT | None:
        return self.session.get(self._model, record_id)

    def require(self, record_id: UUID) -> RecordT:
        record = self.get(record_id)
        if record is None:
            raise self._not_found(record_id)
        return record

    def _lock(self, record_id: UUID) -> RecordT:
        """Load the row with a row lock and fresh state, for a read-check-write sequence."""
        record = self.session.get(
            self._model, record_id, with_for_update=True, populate_existing=True
        )
        if record is None:
            raise self._not_found(record_id)
        return record

    def _not_found(self, record_id: UUID) -> NotFoundError:
        return NotFoundError(
            f"The {self._name.replace('_', ' ')} was not found.",
            code=f"{self._name}_not_found",
            details={"id": str(record_id)},
        )

    def _add(
        self,
        record: RecordT,
        *,
        on_unique: AppError | None = None,
        on_foreign_key: AppError | None = None,
    ) -> RecordT:
        self._add_all([record], on_unique=on_unique, on_foreign_key=on_foreign_key)
        return record

    def _add_all(
        self,
        records: Sequence[RecordT],
        *,
        on_unique: AppError | None = None,
        on_foreign_key: AppError | None = None,
    ) -> None:
        try:
            with self.session.begin_nested():
                self.session.add_all(records)
        except IntegrityError as error:
            translated = translate_integrity_error(
                error, on_unique=on_unique, on_foreign_key=on_foreign_key
            )
            if translated is None:
                raise
            raise translated from error
