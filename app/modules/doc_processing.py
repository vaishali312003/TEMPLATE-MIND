"""Deterministic DOCX/PDF parsing and template-schema analysis."""

from collections.abc import Iterable
from pathlib import Path

import fitz  # type: ignore[import-untyped]
from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.core.errors import DocumentParsingError
from app.domain.enums import (
    ContentType,
    DocumentFormat,
    DocumentRegion,
    FieldValueType,
    SemanticType,
)
from app.domain.template_schema import (
    ImageLayout,
    SourceLocation,
    TableColumn,
    TableDefinition,
    TemplateDocument,
    TemplateField,
    TemplateSchema,
    TemplateSection,
)


class ParsedBlock:
    def __init__(
        self,
        *,
        index: int,
        kind: str,
        text: str,
        style: str | None = None,
        region: DocumentRegion = DocumentRegion.BODY,
    ) -> None:
        self.index = index
        self.kind = kind
        self.text = text.strip()
        self.style = style
        self.region = region
        self.page: int | None = None


class DocumentParser:
    def parse_docx(self, path: Path) -> list[ParsedBlock]:
        try:
            document = Document(str(path))
        except Exception as error:
            raise DocumentParsingError("The DOCX document could not be opened.") from error

        blocks: list[ParsedBlock] = []
        index = 0
        for child in document.element.body.iterchildren():
            if isinstance(child, CT_P):
                paragraph = Paragraph(child, document)
                if paragraph.text.strip():
                    blocks.append(
                        ParsedBlock(
                            index=index,
                            kind="paragraph",
                            text=paragraph.text,
                            style=paragraph.style.name if paragraph.style else None,
                        )
                    )
                    index += 1
            elif isinstance(child, CT_Tbl):
                table = Table(child, document)
                rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows]
                if rows:
                    blocks.append(
                        ParsedBlock(index=index, kind="table", text="\n".join(rows))
                    )
                    index += 1

        for region, paragraphs in ((DocumentRegion.HEADER, document.sections[0].header.paragraphs if document.sections else []), (DocumentRegion.FOOTER, document.sections[0].footer.paragraphs if document.sections else [])):
            for paragraph in paragraphs:
                if paragraph.text.strip():
                    blocks.append(
                        ParsedBlock(index=index, kind="paragraph", text=paragraph.text, style=paragraph.style.name if paragraph.style else None, region=region)
                    )
                    index += 1
        return blocks

    def parse_pdf(self, path: Path) -> list[ParsedBlock]:
        try:
            pdf = fitz.open(str(path))
        except Exception as error:
            raise DocumentParsingError("The PDF document could not be opened.") from error

        blocks: list[ParsedBlock] = []
        index = 0
        try:
            for page_number, page in enumerate(pdf, start=1):
                data = page.get_text("dict")
                for block in data.get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    lines = block.get("lines", [])
                    text = "\n".join(
                        "".join(span.get("text", "") for span in line.get("spans", []))
                        for line in lines
                    ).strip()
                    if text:
                        blocks.append(
                            ParsedBlock(index=index, kind="paragraph", text=text)
                        )
                        blocks[-1].page = page_number
                        index += 1
        finally:
            pdf.close()
        return blocks


class TemplateAnalyzer:
    def __init__(self) -> None:
        self.parser = DocumentParser()

    def analyze(self, path: Path, source_format: DocumentFormat) -> TemplateSchema:
        blocks = (
            self.parser.parse_docx(path)
            if source_format is DocumentFormat.DOCX
            else self.parser.parse_pdf(path)
        )
        if not blocks:
            raise DocumentParsingError("The document contains no readable content.")

        title = self._find_title(blocks)
        sections = self._build_sections(blocks)
        document = TemplateDocument(title=title, source_format=source_format, fields=[], sections=sections)
        return TemplateSchema(document=document)

    def _find_title(self, blocks: Iterable[ParsedBlock]) -> str:
        values = list(blocks)
        for block in values:
            if block.region is DocumentRegion.BODY and block.style and "title" in block.style.lower():
                return block.text[:255]
        for block in values:
            if block.region is DocumentRegion.BODY:
                return block.text[:255]
        return "Activity Report"

    def _semantic_type(self, heading: str) -> SemanticType:
        lowered = heading.lower()
        if any(word in lowered for word in ("attend", "participant")):
            return SemanticType.ATTENDANCE
        if any(word in lowered for word in ("photo", "image", "activity", "gallery")):
            return SemanticType.ACTIVITY_IMAGES
        if any(word in lowered for word in ("feedback", "rating", "suggestion")):
            return SemanticType.FEEDBACK
        if any(word in lowered for word in ("objective", "purpose")):
            return SemanticType.OBJECTIVES
        if any(word in lowered for word in ("event", "overview", "details")):
            return SemanticType.EVENT_DETAILS
        return SemanticType.UNKNOWN

    def _slug(self, text: str) -> str:
        slug = "".join(char.lower() if char.isalnum() else "_" for char in text)
        while "__" in slug:
            slug = slug.replace("__", "_")
        return slug.strip("_")[:80] or "section"

    def _build_sections(self, blocks: list[ParsedBlock]) -> list[TemplateSection]:
        headings = [
            block for block in blocks
            if block.region is DocumentRegion.BODY
            and (
                (block.style and "heading" in block.style.lower())
                or (block.kind == "paragraph" and block.text.endswith(":"))
            )
        ]
        if not headings:
            return [
                TemplateSection(
                    id="document_body",
                    semantic_type=SemanticType.UNKNOWN,
                    order=1,
                    heading=None,
                    content_types=[ContentType.TEXT],
                    required=False,
                    source_location=SourceLocation(region=DocumentRegion.BODY, element_start=0),
                )
            ]

        sections: list[TemplateSection] = []
        seen: set[str] = set()
        for position, heading in enumerate(headings, start=1):
            base = self._slug(heading.text.rstrip(":"))
            section_id = base
            suffix = 2
            while section_id in seen:
                section_id = f"{base}_{suffix}"
                suffix += 1
            seen.add(section_id)
            semantic_type = self._semantic_type(heading.text)
            end = headings[position].index if position < len(headings) else len(blocks)
            between = [block for block in blocks if heading.index < block.index < end]
            content_types, table, image_layout, fields = self._analyze_content(section_id, between)
            sections.append(
                TemplateSection(
                    id=section_id,
                    semantic_type=semantic_type,
                    order=position,
                    heading=heading.text[:255],
                    content_types=content_types,
                    required=False,
                    source_location=(
                        SourceLocation(region=heading.region, page=heading.page)
                        if heading.page is not None
                        else SourceLocation(
                            region=heading.region,
                            element_start=heading.index,
                            element_end=max(end - 1, heading.index),
                        )
                    ),
                    fields=fields,
                    table=table,
                    image_layout=image_layout,
                )
            )
        return sections

    def _analyze_content(
        self, section_id: str, blocks: list[ParsedBlock]
    ) -> tuple[list[ContentType], TableDefinition | None, ImageLayout | None, list[TemplateField]]:
        tables = [block for block in blocks if block.kind == "table"]
        fields: list[TemplateField] = []
        for block in blocks:
            if block.kind != "paragraph" or ":" not in block.text:
                continue
            label, _ = block.text.split(":", 1)
            key = self._slug(label)
            if not key:
                continue
            fields.append(
                TemplateField(
                    key=key,
                    label=label.strip()[:255],
                    value_type=FieldValueType.TEXT,
                    required=False,
                    source_location=(
                        SourceLocation(region=block.region, page=block.page)
                        if block.page is not None
                        else SourceLocation(region=block.region, element_start=block.index)
                    ),
                )
            )

        if tables:
            first = tables[0]
            lines = [line for line in first.text.splitlines() if line]
            headers = [item.strip() for item in lines[0].split("|")] if lines else ["Value"]
            columns = [
                TableColumn(
                    header=(header[:255] if header else f"Column {index + 1}"),
                    key=self._slug(header) if header else f"column_{index + 1}",
                )
                for index, header in enumerate(headers)
            ]
            return [ContentType.TABLE], TableDefinition(columns=columns), None, fields
        if fields:
            return [ContentType.KEY_VALUE], None, None, fields
        return [ContentType.TEXT], None, None, []
