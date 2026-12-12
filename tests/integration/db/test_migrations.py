from collections.abc import Callable

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from app.db import models  # noqa: F401  (registers every table on Base.metadata)
from app.db.base import Base

pytestmark = pytest.mark.integration

EXPECTED_TABLES = {
    "event_data",
    "event_submissions",
    "field_provenance",
    "reports",
    "template_schemas",
    "templates",
    "uploaded_files",
}


def table_names(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def test_upgrade_creates_every_table(migrated_engine: Engine) -> None:
    assert table_names(migrated_engine) == EXPECTED_TABLES | {"alembic_version"}


def test_models_and_migration_describe_the_same_schema(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)

    assert differences == []


def test_downgrade_removes_everything_and_upgrade_restores_it(
    migrated_engine: Engine,
    upgrade_to: Callable[[str], None],
    downgrade_to: Callable[[str], None],
) -> None:
    try:
        downgrade_to("base")
        assert table_names(migrated_engine) == {"alembic_version"}
    finally:
        upgrade_to("head")

    assert table_names(migrated_engine) == EXPECTED_TABLES | {"alembic_version"}
