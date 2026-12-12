"""Declarative base, shared column helpers and column types for all ORM models.

Conventions
* One class per table, named ``<Thing>Record`` so it can never be confused with the Pydantic
  domain model of the same name.
* No ORM relationships: repositories query explicitly, so loading behaviour is always visible.
* JSON columns hold validated domain models (``PydanticJSON``). A column is saved when it is
  *assigned* a new value; mutating a loaded model in place is not tracked, so repositories must
  always assign a new object.
* Constraint and index names follow ``NAMING_CONVENTION`` so migrations are deterministic.
"""

import enum
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import DateTime, Enum, MetaData, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_N_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

ENUM_COLUMN_LENGTH = 32


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class PydanticJSON(TypeDecorator[Any]):
    """A JSONB column that stores a validated Pydantic model (or list of models).

    Values are validated before they are written and again when they are read, so malformed data
    can neither be persisted nor silently returned. ``None`` is stored as SQL ``NULL``.
    """

    impl = JSONB
    cache_ok = True

    def __init__(self, model_type: Any) -> None:
        super().__init__(none_as_null=True)
        self.model_type = model_type
        self._adapter: TypeAdapter[Any] = TypeAdapter(model_type)

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        if value is None:
            return None
        validated = self._adapter.validate_python(value)
        return self._adapter.dump_python(validated, mode="json")

    def process_result_value(self, value: Any, dialect: Dialect) -> Any:
        if value is None:
            return None
        return self._adapter.validate_python(value)


def _enum_values(enum_class: type[enum.Enum]) -> list[str]:
    return [str(member.value) for member in enum_class]


def enum_type(enum_class: type[enum.Enum], name: str) -> Enum:
    """VARCHAR column restricted by a CHECK constraint to the enum's values.

    A non-native enum is used so adding a value is a simple migration, not a PostgreSQL type
    alteration. ``name`` becomes part of the constraint name (see ``NAMING_CONVENTION``).
    """
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=ENUM_COLUMN_LENGTH,
        values_callable=_enum_values,
    )
