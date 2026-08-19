from __future__ import annotations

import io
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from app.materials import outputs_dir, workspace_dir
from app.schemas import GeneratedDocument, PatentConversation

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")
_ORDERED_RE = re.compile(r"^\s*\d+[.)]\s+(.+)$")
_BULLET_RE = re.compile(r"^\s*[-*+]\s+(.+)$")
_IMAGE_RE = re.compile(r"!\[[^]]*]\(([^)]+)\)")


def safe_stem(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", name).strip(" .")
    return cleaned[:100] or "patent-document"


def content_disposition(filename: str) -> str:
    ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename) or "patent.zip"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


class DocumentRenderer:
    def markdown_to_docx(
        self, markdown: str, title: str, patent_type: str, document_type: str, base_dir: Path
    ) -> bytes:
        document = Document()
        section = document.sections[0]
        section.top_margin = Inches(0.8)
        section.bottom_margin = Inches(0.8)
        normal = document.styles["Normal"]
        normal.font.name = "Times New Roman"
        normal.font.size = Pt(11)
        normal.paragraph_format.line_spacing = 1.5
        if normal.element.rPr is not None and normal.element.rPr.rFonts is not None:
            normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

        heading = document.add_heading(title, level=0)
        heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
        metadata = document.add_paragraph()
        metadata.alignment = WD_ALIGN_PARAGRAPH.CENTER
        metadata.add_run(f"{patent_type} · {document_type}").italic = True

        in_code = False
        code_lines: list[str] = []
        table_lines: list[str] = []

        def flush_code() -> None:
            nonlocal code_lines
            if not code_lines:
                return
            paragraph = document.add_paragraph()
            run = paragraph.add_run("\n".join(code_lines))
            run.font.name = "Consolas"
            run.font.size = Pt(9)
            code_lines = []

        def flush_table() -> None:
            nonlocal table_lines
            rows = []
            for line in table_lines:
                values = [cell.strip() for cell in line.strip().strip("|").split("|")]
                if values and all(re.fullmatch(r":?-{3,}:?", value) for value in values):
                    continue
                rows.append(values)
            if rows:
                width = max(len(row) for row in rows)
                table = document.add_table(rows=len(rows), cols=width)
                table.style = "Table Grid"
                for row_index, row in enumerate(rows):
                    for column_index, value in enumerate(row):
                        table.cell(row_index, column_index).text = value
            table_lines = []

        for raw_line in markdown.splitlines():
            line = raw_line.rstrip()
            if line.startswith("```"):
                if in_code:
                    flush_code()
                in_code = not in_code
                continue
            if in_code:
                code_lines.append(line)
                continue
            if line.strip().startswith("|") and line.strip().endswith("|"):
                table_lines.append(line)
                continue
            flush_table()
            if not line.strip():
                document.add_paragraph()
                continue
            image_match = _IMAGE_RE.search(line)
            if image_match:
                image_path = (base_dir / image_match.group(1)).resolve()
                if image_path.is_relative_to(base_dir.resolve()) and image_path.is_file():
                    document.add_picture(str(image_path), width=Inches(5.8))
                    document.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                    continue
            heading_match = _HEADING_RE.match(line)
            if heading_match:
                document.add_heading(
                    heading_match.group(2).strip(),
                    level=min(len(heading_match.group(1)), 4),
                )
            elif bullet := _BULLET_RE.match(line):
                document.add_paragraph(bullet.group(1), style="List Bullet")
            elif ordered := _ORDERED_RE.match(line):
                document.add_paragraph(ordered.group(1), style="List Number")
            elif line.lstrip().startswith(">"):
                paragraph = document.add_paragraph(line.lstrip()[1:].strip())
                paragraph.style = "Quote"
            else:
                document.add_paragraph(line)
        flush_code()
        flush_table()
        target = io.BytesIO()
        document.save(target)
        return target.getvalue()

    def write(
        self,
        conversation: PatentConversation,
        document_type: str,
        title: str,
        markdown: str,
    ) -> GeneratedDocument:
        output_root = outputs_dir(conversation.id)
        output_root.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        version = uuid4().hex[:8]
        label = safe_stem(f"{title}_{document_type}")[:55].rstrip(" ._")
        stem = f"{label}_{timestamp}_{version}"
        markdown_path = output_root / f"{stem}.md"
        docx_path = output_root / f"{stem}.docx"
        markdown_path.write_text(markdown.strip() + "\n", encoding="utf-8")
        docx_path.write_bytes(
            self.markdown_to_docx(
                markdown,
                title,
                conversation.requirements.patent_type,
                document_type,
                workspace_dir(conversation.id),
            )
        )
        root = workspace_dir(conversation.id)
        return GeneratedDocument(
            id=str(uuid4()),
            title=title,
            document_type=document_type,
            markdown_path=str(markdown_path.relative_to(root)),
            docx_path=str(docx_path.relative_to(root)),
            created_at=datetime.now(UTC),
        )


renderer = DocumentRenderer()


def ensure_latest_document(conversation: PatentConversation) -> PatentConversation:
    draft = conversation.latest_draft.strip()
    if len(draft) < 100:
        return conversation
    if conversation.generated_documents:
        latest = conversation.generated_documents[-1]
        root = workspace_dir(conversation.id).resolve()
        latest_path = (root / latest.markdown_path).resolve()
        if latest_path.is_relative_to(root) and latest_path.is_file():
            try:
                if latest_path.read_text(encoding="utf-8").strip() == draft:
                    return conversation
            except OSError:
                pass
    from app.store import store

    document = renderer.write(
        conversation,
        conversation.requirements.document_type,
        conversation.name,
        draft,
    )
    return store.add_generated_document(conversation.id, document, draft) or conversation


def build_export_zip(conversation: PatentConversation) -> tuple[bytes, str]:
    conversation = ensure_latest_document(conversation)
    output_root = outputs_dir(conversation.id).resolve()
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(output_root.rglob("*")):
            if path.is_file() and path.resolve().is_relative_to(output_root):
                archive.write(path, arcname=path.relative_to(output_root))
        manifest = {
            "project": conversation.name,
            "patent_type": conversation.requirements.patent_type,
            "document_type": conversation.requirements.document_type,
            "generated_at": datetime.now(UTC).isoformat(),
            "documents": [item.model_dump(mode="json") for item in conversation.generated_documents],
        }
        archive.writestr("成果清单.json", __import__("json").dumps(manifest, ensure_ascii=False, indent=2))
    filename = f"{safe_stem(conversation.name)}_专利材料_{datetime.now().strftime('%Y%m%d-%H%M')}.zip"
    return archive_buffer.getvalue(), filename
