"""Export a checked paper to Word and PDF, following the APA 7th edition Paper Format in the README."""

import contextlib
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from core.paper import (
    BODY_SECTIONS,
    HEADINGS,
    KEYWORDS_LABEL,
    WATERMARK,
    Paper,
    Table,
    figure_label,
    keywords_line,
    table_label,
)
from tools.checker import check_paper
from tools.citation import format_reference, sort_references

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "paper_template.docx"
FONT_NAME = "Times New Roman"
EAST_ASIAN_FONT = "Microsoft JhengHei"
FONT_SIZE = Pt(12)
TEXT_COLOR = RGBColor(0, 0, 0)
INDENT_NONE = Inches(0)
INDENT_HALF_INCH = Inches(0.5)
FIGURE_WIDTH = Cm(12)
DOCX_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif"}

# APA sets statistical symbols in italics: a symbol, an optional (df), then =, < or >.
STAT_SYMBOL = re.compile(r"\b(p|t|F|r|d|n|N|M|SD)(?=(\([\d.,\s]+\))?\s?[=<>])")
STAT_HEADER = re.compile(r"^(p|t|F|r|d|n|N|M|SD)$")


def _add_run(
    paragraph: Paragraph,
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    superscript: bool = False,
) -> Run:
    run = paragraph.add_run(text)
    run.bold = bold
    run.italic = italic
    run.font.superscript = superscript
    run.font.name = FONT_NAME
    run.font.size = FONT_SIZE
    run.font.color.rgb = TEXT_COLOR
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), EAST_ASIAN_FONT)
    return run


def _add_markdown_text(paragraph: Paragraph, text: str, *, bold: bool = False) -> None:
    """Add text to a paragraph; `*text*` becomes italic."""
    for index, part in enumerate(re.split(r"\*(.+?)\*", text)):
        if part:
            _add_run(paragraph, part, bold=bold, italic=index % 2 == 1)


def _add_stat_text(paragraph: Paragraph, text: str, *, bold: bool = False, italic: bool = False) -> None:
    """Add text to a paragraph with APA statistical symbols italicized."""
    last = 0
    for match in STAT_SYMBOL.finditer(text):
        if match.start() > last:
            _add_run(paragraph, text[last : match.start()], bold=bold, italic=italic)
        _add_run(paragraph, match.group(1), bold=bold, italic=True)
        last = match.end()
    if last < len(text):
        _add_run(paragraph, text[last:], bold=bold, italic=italic)


def _add_paragraph(
    document: Any,
    text: str = "",
    *,
    style: str = "Normal",
    align: Any = WD_ALIGN_PARAGRAPH.LEFT,
    bold: bool = False,
    italic: bool = False,
    first_line_indent: Any = INDENT_NONE,
    left_indent: Any = INDENT_NONE,
    line_spacing: float = 2.0,
    page_break_before: bool = False,
    keep_with_next: bool = False,
    parse_italics: bool = False,
    italicize_stats: bool = False,
) -> Paragraph:
    paragraph: Paragraph = document.add_paragraph(style=style)
    paragraph.alignment = align
    paragraph.paragraph_format.line_spacing = line_spacing
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.left_indent = left_indent
    paragraph.paragraph_format.first_line_indent = first_line_indent
    paragraph.paragraph_format.page_break_before = page_break_before
    paragraph.paragraph_format.keep_with_next = keep_with_next
    if text:
        if parse_italics:
            _add_markdown_text(paragraph, text, bold=bold)
        elif italicize_stats:
            _add_stat_text(paragraph, text, bold=bold, italic=italic)
        else:
            _add_run(paragraph, text, bold=bold, italic=italic)
    return paragraph


def _add_body(document: Any, text: str, *, indent: Any = INDENT_HALF_INCH) -> None:
    for line in text.splitlines():
        if line.strip():
            _add_paragraph(document, line.strip(), first_line_indent=indent, italicize_stats=True)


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


def _add_page_number_field(paragraph: Paragraph) -> None:
    begin = _add_run(paragraph, "")
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    begin._element.append(fld_begin)

    instruction = _add_run(paragraph, "")
    instruction_text = OxmlElement("w:instrText")
    instruction_text.set(qn("xml:space"), "preserve")
    instruction_text.text = " PAGE "
    instruction._element.append(instruction_text)

    separate = _add_run(paragraph, "")
    fld_separate = OxmlElement("w:fldChar")
    fld_separate.set(qn("w:fldCharType"), "separate")
    separate._element.append(fld_separate)

    end = _add_run(paragraph, "")
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    end._element.append(fld_end)


def _add_header(document: Any) -> None:
    for section in document.sections:
        section.different_first_page_header_footer = False
        section.header.is_linked_to_previous = False
        section.header_distance = INDENT_HALF_INCH
        header = section.header.paragraphs[0] if section.header.paragraphs else section.header.add_paragraph()
        for run in list(header.runs):
            run._element.getparent().remove(run._element)
        header.paragraph_format.tab_stops.clear_all()
        header.alignment = WD_ALIGN_PARAGRAPH.LEFT
        header.paragraph_format.space_before = Pt(0)
        header.paragraph_format.space_after = Pt(0)
        header.paragraph_format.line_spacing = 1.0
        header.paragraph_format.first_line_indent = Inches(0)
        printable_width = section.page_width - section.left_margin - section.right_margin
        header.paragraph_format.tab_stops.add_tab_stop(printable_width, WD_TAB_ALIGNMENT.RIGHT)
        _add_run(header, WATERMARK)
        _add_run(header, "\t")
        _add_page_number_field(header)


def _add_title_page(document: Any, paper: Paper) -> None:
    for _ in range(3):
        _add_paragraph(document)
    _add_paragraph(document, paper.title, style="Title", align=WD_ALIGN_PARAGRAPH.CENTER, bold=True)
    _add_paragraph(document)

    affiliations = list(dict.fromkeys(author.affiliation for author in paper.authors))
    if paper.authors:
        author_paragraph = _add_paragraph(document, align=WD_ALIGN_PARAGRAPH.CENTER)
        for index, author in enumerate(paper.authors):
            if index:
                separator = (
                    ", " if index < len(paper.authors) - 1 else (", and " if len(paper.authors) > 2 else " and ")
                )
                _add_run(author_paragraph, separator)
            _add_run(author_paragraph, author.name)
            if len(affiliations) > 1:
                _add_run(author_paragraph, str(affiliations.index(author.affiliation) + 1), superscript=True)

    for index, affiliation in enumerate(affiliations, start=1):
        affiliation_paragraph = _add_paragraph(document, align=WD_ALIGN_PARAGRAPH.CENTER)
        if len(affiliations) > 1:
            _add_run(affiliation_paragraph, str(index), superscript=True)
        _add_run(affiliation_paragraph, affiliation)


def _add_abstract_page(document: Any, paper: Paper) -> None:
    _add_paragraph(
        document,
        HEADINGS["abstract"],
        style="Heading 1",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        bold=True,
        page_break_before=True,
        keep_with_next=True,
    )
    _add_body(document, paper.abstract, indent=Inches(0))
    if paper.keywords:
        line = keywords_line(paper.keywords)
        keyword_paragraph = _add_paragraph(document, first_line_indent=INDENT_HALF_INCH)
        _add_run(keyword_paragraph, KEYWORDS_LABEL, italic=True)
        _add_run(keyword_paragraph, line[len(KEYWORDS_LABEL) :])


def _set_border(parent: Any, edge: str, style: str) -> None:
    element = OxmlElement(f"w:{edge}")
    element.set(qn("w:val"), style)
    if style != "none":
        element.set(qn("w:sz"), "6")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), "000000")
    parent.append(element)


def _set_cell_borders(cell: Any, *, top: str = "none", bottom: str = "none") -> None:
    tc_properties = cell._tc.get_or_add_tcPr()
    existing = tc_properties.find(qn("w:tcBorders"))
    if existing is not None:
        tc_properties.remove(existing)
    borders = OxmlElement("w:tcBorders")
    _set_border(borders, "top", top)
    _set_border(borders, "bottom", bottom)
    _set_border(borders, "left", "none")
    _set_border(borders, "right", "none")
    tc_properties.append(borders)


def _style_apa_table(grid: Any) -> None:
    table_properties = grid._tbl.tblPr
    existing_width = table_properties.find(qn("w:tblW"))
    if existing_width is not None:
        table_properties.remove(existing_width)
    table_width = OxmlElement("w:tblW")
    table_width.set(qn("w:w"), "5000")
    table_width.set(qn("w:type"), "pct")
    table_properties.append(table_width)

    existing_borders = table_properties.find(qn("w:tblBorders"))
    if existing_borders is not None:
        table_properties.remove(existing_borders)
    borders = OxmlElement("w:tblBorders")
    for edge, style in (
        ("top", "single"),
        ("bottom", "single"),
        ("left", "none"),
        ("right", "none"),
        ("insideH", "none"),
        ("insideV", "none"),
    ):
        _set_border(borders, edge, style)
    table_properties.append(borders)

    header_tr_properties = grid.rows[0]._tr.get_or_add_trPr()
    header_tr_properties.append(OxmlElement("w:tblHeader"))

    last_row_index = len(grid.rows) - 1
    for row_index, row in enumerate(grid.rows):
        top_border = "single" if row_index == 0 else "none"
        bottom_border = "single" if row_index in (0, last_row_index) else "none"
        for cell in row.cells:
            _set_cell_borders(cell, top=top_border, bottom=bottom_border)


def _populate_cell(cell: Any, text: str, column_index: int, *, is_header: bool = False) -> None:
    paragraph = cell.paragraphs[0]
    paragraph.clear()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT if column_index == 0 else WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.line_spacing = 1.5
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.first_line_indent = INDENT_NONE
    if is_header and STAT_HEADER.match(text.strip()):
        _add_run(paragraph, text, italic=True)
    elif is_header:
        _add_run(paragraph, text)
    else:
        _add_stat_text(paragraph, text)


def _add_table(document: Any, number: int, table: Table) -> None:
    _add_paragraph(document, table_label(number), bold=True, keep_with_next=True)
    _add_paragraph(document, table.caption, italic=True, keep_with_next=True)
    if not table.headers:
        return
    grid = document.add_table(rows=1, cols=len(table.headers))
    for column_index, (cell, header) in enumerate(zip(grid.rows[0].cells, table.headers, strict=True)):
        _populate_cell(cell, header, column_index, is_header=True)
    for row in table.rows:
        for column_index, (cell, value) in enumerate(zip(grid.add_row().cells, row, strict=True)):
            _populate_cell(cell, value, column_index)
    _style_apa_table(grid)


def _add_figures_and_tables(document: Any, paper: Paper, section: str) -> None:
    """Add the figures printed after `section`, numbered across the paper, and after the Results the tables."""
    for number, figure in enumerate(paper.figures, start=1):
        if figure.section != section:
            continue
        _add_paragraph(document, figure_label(number), bold=True, keep_with_next=True)
        _add_paragraph(document, figure.caption, italic=True, keep_with_next=True)
        image_paragraph = _add_paragraph(document)
        image_paragraph.add_run().add_picture(str(_figure_file(figure.path)), width=FIGURE_WIDTH)
    for number, table in enumerate(paper.tables, start=1):
        if section == "results":
            _add_table(document, number, table)


def build_document(paper: Paper) -> Any:
    """Build the APA 7th edition Word document from the template."""
    document = Document(str(TEMPLATE))
    _add_header(document)
    _add_title_page(document, paper)
    _add_abstract_page(document, paper)

    # APA repeats the bold centered paper title on page 3 in place of an Introduction heading.
    _add_paragraph(
        document,
        paper.title,
        style="Heading 1",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        bold=True,
        page_break_before=True,
        keep_with_next=True,
    )
    for name in BODY_SECTIONS:
        if name != "introduction":
            _add_paragraph(
                document,
                HEADINGS[name],
                style="Heading 1",
                align=WD_ALIGN_PARAGRAPH.CENTER,
                bold=True,
                keep_with_next=True,
            )
        _add_body(document, getattr(paper, name))
        _add_figures_and_tables(document, paper, name)

    _add_paragraph(
        document,
        HEADINGS["references"],
        style="Heading 1",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        bold=True,
        page_break_before=True,
        keep_with_next=True,
    )
    for reference in sort_references(paper.references):
        _add_paragraph(
            document,
            format_reference(reference),
            left_indent=INDENT_HALF_INCH,
            first_line_indent=Inches(-0.5),
            parse_italics=True,
        )
    return document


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
