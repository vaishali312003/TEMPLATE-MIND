import json

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.db.base import NAMING_CONVENTION, Base, PydanticJSON, enum_type
from app.domain.enums import FileRole, ProcessingStatus, ProvenanceMethod
from app.domain.provenance import SourceReference
from app.domain.template_schema import TemplateSchema

DIALECT = postgresql.dialect()


def test_template_schema_round_trips_through_the_json_column(
    sample_template_schema: TemplateSchema,
) -> None:
    column_type = PydanticJSON(TemplateSchema)

    stored = column_type.process_bind_param(sample_template_schema, DIALECT)
    restored = column_type.process_result_value(json.loads(json.dumps(stored)), DIALECT)

    assert isinstance(stored, dict)
    assert stored["document"]["title"] == "Activity Report"
    assert restored == sample_template_schema


def test_list_of_models_round_trips() -> None:
    column_type = PydanticJSON(list[SourceReference])
    sources = [
        SourceReference(method=ProvenanceMethod.USER_EDIT),
        SourceReference(
            file_id="11111111-1111-1111-1111-111111111111",  # type: ignore[arg-type]
            file_role=FileRole.EVENT_DOCUMENT,
            method=ProvenanceMethod.EXTRACTED,
            locator="page=1",
        ),
    ]

    stored = column_type.process_bind_param(sources, DIALECT)
    restored = column_type.process_result_value(json.loads(json.dumps(stored)), DIALECT)

    assert isinstance(stored, list)
    assert restored == sources


def test_none_is_passed_through_in_both_directions() -> None:
    column_type = PydanticJSON(TemplateSchema)

    assert column_type.process_bind_param(None, DIALECT) is None
    assert column_type.process_result_value(None, DIALECT) is None


def test_invalid_data_is_rejected_on_write() -> None:
    with pytest.raises(ValidationError):
        PydanticJSON(TemplateSchema).process_bind_param({"unexpected": True}, DIALECT)


def test_invalid_stored_data_is_rejected_on_read() -> None:
    with pytest.raises(ValidationError):
        PydanticJSON(TemplateSchema).process_result_value({"schema_version": 2}, DIALECT)


def test_enum_type_stores_values_not_names() -> None:
    column_type = enum_type(ProcessingStatus, "processing_status")

    assert column_type.enums == ["pending", "processing", "completed", "failed"]
    assert column_type.native_enum is False
    assert column_type.length == 32


def test_every_table_is_registered_with_the_naming_convention() -> None:
    from app.db import models

    assert Base.metadata.naming_convention == NAMING_CONVENTION
    assert set(Base.metadata.tables) == {
        "event_data",
        "event_submissions",
        "field_provenance",
        "reports",
        "template_schemas",
        "templates",
        "uploaded_files",
    }
    assert models.__all__
