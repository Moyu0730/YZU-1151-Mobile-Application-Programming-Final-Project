"""Export a checked paper to Word and PDF, following the Paper Format in the README."""

import contextlib
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph

from core.paper import WATERMARK, Paper
from tools.checker import check_paper
from tools.citation import format_reference, sort_references

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "paper_template.docx"
EAST_ASIAN_FONT = "Microsoft JhengHei"
FIGURE_WIDTH = Cm(12)
DOCX_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif"}


def _add_text(paragraph: Paragraph, text: str, bold: bool = False) -> None:
    """Add text to a paragraph; `*text*` becomes italic."""
    for index, part in enumerate(re.split(r"\*(.+?)\*", text)):
        if part:
            run = paragraph.add_run(part)
            run.italic = index % 2 == 1
            run.bold = bold
            run.font.name = "Times New Roman"
            run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), EAST_ASIAN_FONT)


def _add_paragraph(document: Any, text: str, style: str = "Normal", align: Any = None, bold: bool = False) -> Paragraph:
    paragraph: Paragraph = document.add_paragraph(style=style)
    paragraph.alignment = align
    _add_text(paragraph, text, bold)
    return paragraph


def _add_body(document: Any, text: str) -> None:
    for line in text.splitlines():
        if line.strip():
            _add_paragraph(document, line.strip())


def _figure_file(path: str) -> Path:
    """Resolve a figure path; a format that Word cannot embed, such as WebP, is converted to PNG."""
    file = Path(path) if Path(path).is_absolute() else ROOT / path
    if not file.is_file():
        raise FileNotFoundError(f"Figure not found: {path}")
    if file.suffix.lower() in DOCX_IMAGE_SUFFIXES:
        return file
    import importlib

    converted = file.with_suffix(".converted.png")
    importlib.import_module("PIL.Image").open(file).convert("RGB").save(converted)
    return converted


def _add_header(document: Any) -> None:
    for section in document.sections:
        section.different_first_page_header_footer = False
        section.header.is_linked_to_previous = False
        header = section.header.paragraphs[0] if section.header.paragraphs else section.header.add_paragraph()
        for run in list(header.runs):
            run._element.getparent().remove(run._element)
        header.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_text(header, WATERMARK)
        for run in header.runs:
            run.font.size = Pt(9)


def build_document(paper: Paper) -> Any:
    """Build the Word document from the template."""
    document = Document(str(TEMPLATE))
    _add_header(document)
    center = WD_ALIGN_PARAGRAPH.CENTER

    _add_paragraph(document, paper.title, "Title", center)
    for author in paper.authors:
        _add_paragraph(document, f"{author.name}, {author.affiliation}", align=center)

    _add_paragraph(document, "Abstract", "Heading 1")
    _add_body(document, paper.abstract)
    if paper.keywords:
        _add_paragraph(document, f"Keywords: {', '.join(paper.keywords)}")

    for number, (heading, name) in enumerate(
        (("Related Work", "related_work"), ("Method", "method"), ("Results", "results"), ("Conclusion", "conclusion")),
        start=1,
    ):
        _add_paragraph(document, f"{number}. {heading}", "Heading 1")
        _add_body(document, getattr(paper, name))
        if name == "results":
            _add_tables_and_figures(document, paper)

    _add_paragraph(document, "References", "Heading 1")
    for reference in sort_references(paper.references):
        paragraph = _add_paragraph(document, format_reference(reference))
        paragraph.paragraph_format.left_indent = Cm(1.27)
        paragraph.paragraph_format.first_line_indent = Cm(-1.27)
    return document


def _add_tables_and_figures(document: Any, paper: Paper) -> None:
    for number, table in enumerate(paper.tables, start=1):
        _add_paragraph(document, f"Table {number}. {table.caption}", bold=True)
        grid = document.add_table(rows=1, cols=len(table.headers), style="Table Grid")
        for cell, header in zip(grid.rows[0].cells, table.headers, strict=True):
            cell.text = ""
            _add_text(cell.paragraphs[0], header, bold=True)
        for row in table.rows:
            for cell, value in zip(grid.add_row().cells, row, strict=True):
                cell.text = ""
                _add_text(cell.paragraphs[0], value)
    for number, figure in enumerate(paper.figures, start=1):
        document.add_picture(str(_figure_file(figure.path)), width=FIGURE_WIDTH)
        document.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _add_paragraph(document, f"Figure {number}. {figure.caption}", align=WD_ALIGN_PARAGRAPH.CENTER, bold=True)


def convert_to_pdf(docx_path: Path, pdf_path: Path) -> None:
    """Convert with Microsoft Word (docx2pdf), or with LibreOffice when Word is not available."""
    # docx2pdf fails in many ways when Word is missing; any failure falls through to LibreOffice.
    with contextlib.suppress(Exception):
        from docx2pdf import convert

        convert(str(docx_path), str(pdf_path))
        if pdf_path.is_file():
            return
    soffice = shutil.which("soffice")
    if soffice is None:
        raise RuntimeError("PDF export needs Microsoft Word or LibreOffice (soffice)")
    subprocess.run(  # noqa: S603
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(pdf_path.parent), str(docx_path)], check=True
    )
    if not pdf_path.is_file():
        raise RuntimeError("PDF export failed")


def export_paper(paper: Paper, out_dir: str = "output") -> tuple[str, str]:
    """Check the paper, then write Word and PDF files; return (docx path, pdf path)."""
    errors = check_paper(paper)
    if errors:
        raise ValueError("Export blocked: " + "; ".join(errors))
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    docx_path = folder / f"paper_{datetime.now():%Y%m%d_%H%M%S_%f}.docx"
    pdf_path = docx_path.with_suffix(".pdf")
    build_document(paper).save(str(docx_path))
    convert_to_pdf(docx_path, pdf_path)
    return str(docx_path), str(pdf_path)
