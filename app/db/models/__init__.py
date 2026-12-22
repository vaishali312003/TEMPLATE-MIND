"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.db.models.event_data import EventDataRecord
from app.db.models.event_submission import EventSubmissionRecord
from app.db.models.field_provenance import FieldProvenanceRecord
from app.db.models.report import ReportRecord
from app.db.models.template import TemplateRecord
from app.db.models.template_schema import TemplateSchemaRecord
from app.db.models.uploaded_file import UploadedFileRecord

__all__ = [
    "EventDataRecord",
    "EventSubmissionRecord",
    "FieldProvenanceRecord",
    "ReportRecord",
    "TemplateRecord",
    "TemplateSchemaRecord",
    "UploadedFileRecord",
]
