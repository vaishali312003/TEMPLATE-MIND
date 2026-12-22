"""Initial schema: files, templates, schemas, submissions, event data, reports, provenance.

Revision ID: 0001
Revises:
Create Date: 2026-11-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(
        *values,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=32,
    )


def _processing_status() -> sa.Enum:
    return _enum("processing_status", "pending", "processing", "completed", "failed")


def _created_at() -> sa.Column[sa.DateTime]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def _updated_at() -> sa.Column[sa.DateTime]:
    return sa.Column(
        "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "event_submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("status", _processing_status(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)", name="error_matches_status"
        ),
    )

    op.create_table(
        "uploaded_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "role",
            _enum("file_role", "template", "event_document", "attendance", "feedback", "image"),
            nullable=False,
        ),
        sa.Column("submission_id", sa.Uuid(), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("extension", sa.String(length=16), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["submission_id"], ["event_submissions.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("storage_key"),
        sa.CheckConstraint("size_bytes >= 0", name="size_non_negative"),
        sa.CheckConstraint("char_length(sha256) = 64", name="sha256_length"),
        sa.CheckConstraint(
            "(role = 'template') = (submission_id IS NULL)", name="role_matches_owner"
        ),
    )
    op.create_index(op.f("ix_uploaded_files_submission_id"), "uploaded_files", ["submission_id"])

    op.create_table(
        "templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("source_format", _enum("document_format", "docx", "pdf"), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("status", _processing_status(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["file_id"], ["uploaded_files.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("file_id"),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)", name="error_matches_status"
        ),
    )

    op.create_table(
        "template_schemas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("template_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("definition", postgresql.JSONB(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["template_id"], ["templates.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("template_id", "version"),
        sa.CheckConstraint("version >= 1", name="version_positive"),
    )

    op.create_table(
        "event_data",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["submission_id"], ["event_submissions.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("submission_id"),
    )

    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("template_id", sa.Uuid(), nullable=False),
        sa.Column("template_schema_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            _enum("report_status", "generating", "draft", "approved", "exported", "failed"),
            nullable=False,
        ),
        sa.Column("mapping", postgresql.JSONB(), nullable=True),
        sa.Column("event_data", postgresql.JSONB(), nullable=True),
        sa.Column("validation", postgresql.JSONB(), nullable=True),
        sa.Column("draft_docx_key", sa.String(length=512), nullable=True),
        sa.Column("draft_pdf_key", sa.String(length=512), nullable=True),
        sa.Column("final_docx_key", sa.String(length=512), nullable=True),
        sa.Column("final_pdf_key", sa.String(length=512), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("exported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("generation_duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        _created_at(),
        _updated_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["template_id"], ["templates.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["template_schema_id"], ["template_schemas.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["submission_id"], ["event_submissions.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)", name="error_matches_status"
        ),
        sa.CheckConstraint(
            "exported_at IS NULL OR approved_at IS NOT NULL", name="exported_requires_approval"
        ),
        sa.CheckConstraint("generation_duration_ms >= 0", name="duration_non_negative"),
    )
    op.create_index(op.f("ix_reports_template_id"), "reports", ["template_id"])
    op.create_index(op.f("ix_reports_submission_id"), "reports", ["submission_id"])

    op.create_table(
        "field_provenance",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("field_path", sa.String(length=255), nullable=False),
        sa.Column("sources", postgresql.JSONB(), nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("report_id", "field_path"),
    )


def downgrade() -> None:
    op.drop_table("field_provenance")
    op.drop_table("reports")
    op.drop_table("event_data")
    op.drop_table("template_schemas")
    op.drop_table("templates")
    op.drop_table("uploaded_files")
    op.drop_table("event_submissions")
