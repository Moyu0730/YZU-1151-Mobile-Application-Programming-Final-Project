"""Export a checked paper to Word and PDF, following the two-column Paper Format in the README."""

import contextlib
import logging
import platform
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from core import equation
from core.paper import (
    BODY_SECTIONS,
    FIGURE_LABEL,
    HEADINGS,
    KEYWORDS_LABEL,
    TABLE_LABEL,
    WATERMARK,
    Figure,
    Paper,
    Table,
    figure_label,
    keywords_line,
    links,
    place_after,
    table_label,
)
from tools import word_layout
from tools.chart import load_font
from tools.checker import check_paper
from tools.citation import format_reference

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "paper_template.docx"
FONT_NAME = "Times New Roman"
EAST_ASIAN_FONT = "PMingLiU"  # a serif font as well
TITLE_SIZE = Pt(20)
HEADING_SIZE = Pt(12)
AUTHOR_SIZE = Pt(11)
FONT_SIZE = Pt(10)
SMALL_SIZE = Pt(9)  # header, affiliations, captions, tables and references
TEXT_COLOR = RGBColor(0, 0, 0)
LINK_COLOR = RGBColor(0x00, 0x00, 0x80)  # dark blue without a line, as in conference papers
WATERMARK_COLOR = RGBColor(0xA6, 0xA6, 0xA6)
INDENT_NONE = Cm(0)
INDENT = Cm(0.4)
COLUMN_GAP = Cm(0.6)
KEEP_PAPERS = 3  # in the output folder; every export removes the older ones
PAPER_SUFFIXES = (".docx", ".pdf")
WORK_FILE = re.compile(r"(?:[a-z]+_[0-9a-f]{32}\.png|[0-9a-f]{32})")  # a drawn chart, or the folder of the uploads
MAX_NAME_LENGTH = 120  # as the topic box; keeps the path within the limit of Windows
MAX_FIGURE_HEIGHT = Cm(9)  # a figure that does not fit moves to the next column and leaves its height empty
NO_SPACE = Pt(0)
BLOCK_GAP = Pt(8)  # above and below headings, figures and tables
EQUATION_GAP = Pt(4)
STRUT_LINE = Pt(13)  # a line of a fraction in brackets
REFERENCE_INDENT = Cm(0.65)  # the text of a reference stands beside its number
CAPTION_GAP = Pt(5)  # between a figure or table and the caption below it
DOCX_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif"}

# APA sets statistical symbols in italics: a symbol, an optional (df), then a comparison sign. SD, SE, Cohen's d
# "p value" and "t test" are symbols without a sign too. The same pattern is in assets/js/index.js.
STAT_SYMBOL = re.compile(
    r"\b(?:p|t|F|r|d|df|n|N|M|SD|SE)(?=(?:\([\d.,\s]+\))?\s?[=<>\u2264\u2265])"
    r"|\b(?:SD|SE)(?=[sS]?\b)|(?<=\b(?:Cohen|COHEN)['\u2019][sS] )d\b|\bp(?=[ -](?:values?|VALUES?)\b)"
    r"|\b[tF](?=[ -](?:tests?|statistics?|TESTS?|STATISTICS?)\b)|\bn(?= (?:per group|PER GROUP)\b)"
    r"|\b[pt](?= ?(?:\u503c|\u6aa2\u5b9a|\u7d71\u8a08))",  # p value, t test and t statistic in Chinese
    re.ASCII,
)
STAT_VALUE = re.compile(r"((?:\([\d.,\s]+\))?)\s?([=<>\u2264\u2265])\s?([-\u2212]?[\d.,]*\d%?)")
_NO_CAPITALS = re.compile(rf"\$\$[^$]+\$\$|{equation.INLINE.pattern}|{STAT_SYMBOL.pattern}", re.ASCII)
MATH_FONT = "Cambria Math"  # the font of Word's own equations
STAT_HEADER = re.compile(r"^(p|t|F|r|d|n|N|M|SD)$")


def capitals(text: str) -> str:
    """The text in capital letters; equations and symbols keep their case, because p and P are two things."""
    last, parts = 0, []
    for match in _NO_CAPITALS.finditer(text):
        parts += [text[last : match.start()].upper(), match[0]]
        last = match.end()
    return "".join(parts) + text[last:].upper()


def _add_run(
    paragraph: Paragraph,
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    superscript: bool = False,
    size: Pt = FONT_SIZE,
) -> Run:
    run = paragraph.add_run(text)
    run.bold = bold
    run.italic = italic
    run.font.superscript = superscript
    run.font.name = FONT_NAME
    run.font.size = size
    run.font.color.rgb = TEXT_COLOR
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), EAST_ASIAN_FONT)
    return run


def _add_markdown_text(paragraph: Paragraph, text: str, *, bold: bool = False, size: Pt = FONT_SIZE) -> None:
    """Add text to a paragraph; `*text*` becomes italic."""
    for index, part in enumerate(re.split(r"\*(.+?)\*", text)):
        if part:
            _add_run(paragraph, part, bold=bold, italic=index % 2 == 1, size=size)


def _math(tag: str, *children: Any, **values: str) -> Any:
    element = OxmlElement(f"m:{tag}")
    for name, value in values.items():
        element.set(qn(f"m:{name}"), value)
    element.extend(children)
    return element


def _math_style(font: str = MATH_FONT, size: Pt = FONT_SIZE) -> Any:
    fonts, half_points = OxmlElement("w:rFonts"), OxmlElement("w:sz")
    for name in ("w:ascii", "w:hAnsi", "w:cs"):
        fonts.set(qn(name), font)
    half_points.set(qn("w:val"), str(int(size.pt * 2)))
    style = OxmlElement("w:rPr")
    style.extend([fonts, *([OxmlElement("w:i")] if font == MATH_FONT else []), half_points])
    return style


def _math_properties(tag: str, *children: Any) -> Any:
    """Properties of a part Word draws: only the math font has brackets and roots as tall as what they enclose."""
    return _math(tag, *children, _math("ctrlPr", _math_style()))


def _math_run(text: str, *, font: str = MATH_FONT, size: Pt = FONT_SIZE) -> Any:
    """Text of a Word equation; Word itself slants the letters and sets the space around the signs."""
    content = _math("t")
    content.text = text
    return _math("r", *([] if font == MATH_FONT else [_math("rPr", _math("nor"))]), _math_style(font, size), content)


def _math_lines(node: equation.Node) -> int:
    """How many lines an equation is high: a fraction adds those of its top and bottom."""
    lines = [_math_lines(part) for part in node[1:] if isinstance(part, list)] or [1]
    return sum(lines) if node[0] == "frac" else max(lines)


def _math_strut(lines: int) -> Any:
    """Two empty rows set apart: Word draws brackets a little lower than a fraction, this lifts them to its height."""
    # A phantom would do, but Word prints it when formatting marks are shown.
    spacing = _math("rSpRule", val="3"), _math("rSp", val=str(int(lines * STRUT_LINE.twips)))  # 3: exactly
    rows = [_math("e", _math_run("\u200b")) for _ in range(2)]
    return _math("eqArr", _math_properties("eqArrPr", *spacing), *rows)


def _math_nodes(node: equation.Node) -> list[Any]:
    kind, *parts = node
    if kind in ("num", "name", "op"):
        return [_math_run(parts[0])]
    if kind == "row":
        return [element for part in parts for element in _math_nodes(part)]
    if kind == "frac":
        top, bottom = (_math(tag, *_math_nodes(part)) for tag, part in zip(("num", "den"), parts, strict=True))
        return [_math("f", _math_properties("fPr"), top, bottom)]
    if kind == "paren":
        lines = _math_lines(parts[0])
        strut = [_math_strut(lines)] if lines > 1 else []
        return [_math("d", _math_properties("dPr"), _math("e", *strut, *_math_nodes(parts[0])))]
    if kind == "sqrt":
        hidden = _math_properties("radPr", _math("degHide", val="1"))
        return [_math("rad", hidden, _math("deg"), _math("e", *_math_nodes(parts[0])))]
    base, below, above = parts
    scripts = [_math(tag, *_math_nodes(part)) for tag, part in (("sub", below), ("sup", above)) if part]
    tag = "sSubSup" if len(scripts) == 2 else "sSub" if below else "sSup"
    return [_math(tag, _math_properties(f"{tag}Pr"), _math("e", *_math_nodes(base)), *scripts)]


def _on_one_line(node: equation.Node) -> equation.Node:
    """An equation inside a sentence: a/b instead of a fraction, so the line keeps its height."""
    kind, *parts = node
    if kind in ("num", "name", "op"):
        return node
    parts = [part and _on_one_line(part) for part in parts]
    if kind != "frac":
        return [kind, *parts]
    top, bottom = (["paren", part] if part[0] == "row" else part for part in parts)
    return ["row", top, ["num", "/"], bottom]


def _add_equation(document: Any, text: str, number: int) -> None:
    """Add a centered Word equation with its number at the right edge of the column."""
    paragraph = _add_paragraph(document, space_before=EQUATION_GAP, space_after=EQUATION_GAP)
    mark = _math("t")
    mark.text = "#"  # Word sets what follows at the right edge
    line = _math("e", *_math_nodes(equation.parse(text)), _math("r", mark), _math_run(f"({number})", font=FONT_NAME))
    array = _math("eqArr", _math("eqArrPr", _math("maxDist", val="1")), line)
    paragraph._p.append(_math("oMathPara", _math("oMath", array)))
    _bookmark(paragraph, f"eq_{number}")


def _add_stat_text(paragraph: Paragraph, text: str, *, size: Pt = FONT_SIZE) -> None:
    """Add text to a paragraph with its `$symbols$` and APA statistics as Word equations."""
    position = 0
    for match in equation.INLINE.finditer(text):
        try:
            node = equation.parse(match[1])
        except ValueError:  # printed as it is
            continue
        _add_statistics(paragraph, text[position : match.start()], size)
        paragraph._p.append(_math("oMath", *_math_nodes(_on_one_line(node))))
        position = match.end()
    _add_statistics(paragraph, text[position:], size)


def _bookmark(paragraph: Paragraph, name: str) -> None:
    """Make a paragraph the target of the links to `name`, such as fig_1."""
    start, end = OxmlElement("w:bookmarkStart"), OxmlElement("w:bookmarkEnd")
    number = str(len(paragraph.part.element.findall(f".//{qn('w:bookmarkStart')}")) + 1)
    for mark in (start, end):
        mark.set(qn("w:id"), number)
    start.set(qn("w:name"), name)
    first = paragraph._p.pPr
    if first is None:
        paragraph._p.insert(0, start)
    else:
        first.addnext(start)
    paragraph._p.append(end)


def _add_text(paragraph: Paragraph, text: str, size: Pt) -> None:
    """Add plain text; citations, "Figure 2", "Table 1" and "Equation (1)" in it link to their target."""
    last = 0
    for start, end, name in links(text):
        if start > last:
            _add_run(paragraph, text[last:start], size=size)
        run = _add_run(paragraph, text[start:end], size=size)
        run.font.color.rgb = LINK_COLOR
        link = OxmlElement("w:hyperlink")
        link.set(qn("w:anchor"), name)
        link.set(qn("w:history"), "1")
        run._element.addprevious(link)
        link.append(run._element)
        last = end
    if last < len(text):
        _add_run(paragraph, text[last:], size=size)


def _drop_dead_links(document: Any) -> None:
    """A link to something the paper does not have becomes plain text."""
    body = document.element.body
    names = {mark.get(qn("w:name")) for mark in body.iter(qn("w:bookmarkStart"))}
    for link in list(body.iter(qn("w:hyperlink"))):
        if link.get(qn("w:anchor")) not in names:
            for run in link.findall(qn("w:r")):
                run.rPr.find(qn("w:color")).set(qn("w:val"), str(TEXT_COLOR))
                link.addprevious(run)
            link.getparent().remove(link)


def _add_statistics(paragraph: Paragraph, text: str, size: Pt) -> None:
    text = text.replace("$$", "")  # around an equation that cannot be read
    last = 0
    for match in STAT_SYMBOL.finditer(text):
        if match.start() > last:
            _add_text(paragraph, text[last : match.start()], size)
        value = STAT_VALUE.match(text, match.end())
        rest = "".join(value.groups()) if value else ""  # M=5.2 or t(58)=4.12 is one equation
        paragraph._p.append(_math("oMath", _math_run(match.group() + rest, size=size)))
        last = value.end() if value else match.end()
    _add_text(paragraph, text[last:], size)


def _add_paragraph(
    document: Any,
    text: str = "",
    *,
    style: str = "Normal",
    align: Any = WD_ALIGN_PARAGRAPH.LEFT,
    size: Pt = FONT_SIZE,
    bold: bool = False,
    first_line_indent: Any = INDENT_NONE,
    left_indent: Any = INDENT_NONE,
    space_before: Pt = NO_SPACE,
    space_after: Pt = NO_SPACE,
    keep_with_next: bool = False,
    parse_italics: bool = False,
    italicize_stats: bool = False,
) -> Paragraph:
    paragraph: Paragraph = document.add_paragraph(style=style)
    paragraph.alignment = align
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.space_before = space_before
    paragraph.paragraph_format.space_after = space_after
    paragraph.paragraph_format.left_indent = left_indent
    paragraph.paragraph_format.first_line_indent = first_line_indent
    paragraph.paragraph_format.keep_with_next = keep_with_next
    if style != "Normal":  # the template hyphenates the text; a title or heading keeps its words whole
        paragraph._p.get_or_add_pPr().insert_element_before(OxmlElement("w:suppressAutoHyphens"), "w:spacing")
    if text:
        if parse_italics:
            _add_markdown_text(paragraph, text, bold=bold, size=size)
        elif italicize_stats:
            _add_stat_text(paragraph, text, size=size)
        else:
            _add_run(paragraph, text, bold=bold, size=size)
    return paragraph


def _add_heading(document: Any, text: str, *, space_before: Pt = BLOCK_GAP) -> None:
    _add_paragraph(
        document,
        text,
        style="Heading 1",
        size=HEADING_SIZE,
        bold=True,
        space_before=space_before,
        space_after=Pt(3),
        keep_with_next=True,
    )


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
    begin = _add_run(paragraph, "", size=SMALL_SIZE)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    begin._element.append(fld_begin)

    instruction = _add_run(paragraph, "", size=SMALL_SIZE)
    instruction_text = OxmlElement("w:instrText")
    instruction_text.set(qn("xml:space"), "preserve")
    instruction_text.text = " PAGE "
    instruction._element.append(instruction_text)

    separate = _add_run(paragraph, "", size=SMALL_SIZE)
    fld_separate = OxmlElement("w:fldChar")
    fld_separate.set(qn("w:fldCharType"), "separate")
    separate._element.append(fld_separate)

    end = _add_run(paragraph, "", size=SMALL_SIZE)
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    end._element.append(fld_end)


def _add_header(document: Any) -> None:
    for section in document.sections:
        section.different_first_page_header_footer = False
        section.header.is_linked_to_previous = False
        section.header_distance = Cm(1)
        header = section.header.paragraphs[0] if section.header.paragraphs else section.header.add_paragraph()
        for run in list(header.runs):
            run._element.getparent().remove(run._element)
        header.paragraph_format.tab_stops.clear_all()
        header.alignment = WD_ALIGN_PARAGRAPH.LEFT
        header.paragraph_format.space_before = Pt(0)
        header.paragraph_format.space_after = Pt(0)
        header.paragraph_format.line_spacing = 1.0
        header.paragraph_format.first_line_indent = INDENT_NONE
        printable_width = section.page_width - section.left_margin - section.right_margin
        header.paragraph_format.tab_stops.add_tab_stop(printable_width, WD_TAB_ALIGNMENT.RIGHT)
        _add_run(header, WATERMARK, size=SMALL_SIZE).font.color.rgb = WATERMARK_COLOR
        _add_run(header, "\t", size=SMALL_SIZE)
        _add_page_number_field(header)


def _add_front_matter(document: Any, paper: Paper) -> None:
    """Add the full-width block above the columns: title, authors, affiliations, abstract and keywords."""
    _add_paragraph(document, paper.title, style="Title", size=TITLE_SIZE, bold=True, space_after=BLOCK_GAP)

    affiliations = list(dict.fromkeys(author.affiliation for author in paper.authors))
    if paper.authors:
        author_paragraph = _add_paragraph(document, space_after=Pt(3))
        for index, author in enumerate(paper.authors):
            if index:
                separator = (
                    ", " if index < len(paper.authors) - 1 else (", and " if len(paper.authors) > 2 else " and ")
                )
                _add_run(author_paragraph, separator, bold=True, size=AUTHOR_SIZE)
            _add_run(author_paragraph, author.name, bold=True, size=AUTHOR_SIZE)
            if len(affiliations) > 1:
                number = str(affiliations.index(author.affiliation) + 1)
                _add_run(author_paragraph, number, bold=True, superscript=True, size=AUTHOR_SIZE)

    for index, affiliation in enumerate(affiliations, start=1):
        affiliation_paragraph = _add_paragraph(document)
        if len(affiliations) > 1:
            _add_run(affiliation_paragraph, str(index), superscript=True, size=SMALL_SIZE)
        _add_run(affiliation_paragraph, affiliation, size=SMALL_SIZE)

    _add_heading(document, HEADINGS["abstract"])
    _add_body(document, paper, "abstract")
    if paper.keywords:
        line = keywords_line(paper.keywords)
        keyword_paragraph = _add_paragraph(document, space_before=Pt(4))
        _add_run(keyword_paragraph, KEYWORDS_LABEL, bold=True, italic=True)
        _add_run(keyword_paragraph, line[len(KEYWORDS_LABEL) :], italic=True)


def _start_columns(document: Any) -> None:
    """End the full-width block with a rule; everything added after it flows in two columns."""
    rule = document.paragraphs[-1]  # Word draws no border on the empty paragraph that holds the section break
    rule.paragraph_format.space_after = BLOCK_GAP
    borders = OxmlElement("w:pBdr")
    _set_border(borders, "bottom", "single")
    borders[0].set(qn("w:space"), "4")
    rule._p.get_or_add_pPr().insert_element_before(borders, "w:spacing")
    section = document.add_section(WD_SECTION.CONTINUOUS)
    columns = section._sectPr.find(qn("w:cols"))
    columns.set(qn("w:num"), "2")
    columns.set(qn("w:space"), str(COLUMN_GAP.twips))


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

    margins = OxmlElement("w:tblCellMar")  # none, so the rules are exactly one column wide
    for edge in ("left", "right"):
        margin = OxmlElement(f"w:{edge}")
        margin.set(qn("w:w"), "0")
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    table_properties.append(margins)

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
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.space_before = Pt(1)
    paragraph.paragraph_format.space_after = Pt(1)
    paragraph.paragraph_format.first_line_indent = INDENT_NONE
    if is_header and STAT_HEADER.match(text.strip()):
        paragraph._p.append(_math("oMath", _math_run(text.strip(), size=SMALL_SIZE)))
    elif is_header:
        _add_run(paragraph, text, size=SMALL_SIZE)
    else:
        _add_stat_text(paragraph, text, size=SMALL_SIZE)


def _column_width(document: Any) -> int:
    page = document.sections[-1]
    return int(page.page_width - page.left_margin - page.right_margin - COLUMN_GAP) // 2


def _add_caption(document: Any, label: str, caption: str, *, above: bool = False) -> Paragraph:
    """Add "Figure 1. Caption", the label in italics: centered on one line, justified on more."""
    width = load_font(100).getlength(f"{label}. {caption}") / 100 * SMALL_SIZE
    align = WD_ALIGN_PARAGRAPH.CENTER if width < _column_width(document) else WD_ALIGN_PARAGRAPH.JUSTIFY
    before, after = (BLOCK_GAP, CAPTION_GAP) if above else (CAPTION_GAP, BLOCK_GAP)
    paragraph = _add_paragraph(document, align=align, space_before=before, space_after=after, keep_with_next=above)
    _add_run(paragraph, f"{label}. ", italic=True, size=SMALL_SIZE)
    _add_run(paragraph, caption, size=SMALL_SIZE)
    return paragraph


def _add_table(document: Any, number: int, table: Table) -> None:
    if not table.headers:
        _add_caption(document, table_label(number), table.caption)
        return
    _bookmark(_add_caption(document, table_label(number), table.caption, above=True), f"tab_{number}")
    grid = document.add_table(rows=1, cols=len(table.headers))
    for column_index, (cell, header) in enumerate(zip(grid.rows[0].cells, table.headers, strict=True)):
        _populate_cell(cell, header, column_index, is_header=True)
    for row in table.rows:
        for column_index, (cell, value) in enumerate(zip(grid.add_row().cells, row, strict=True)):
            _populate_cell(cell, value, column_index)
    _style_apa_table(grid)
    for table_row in grid.rows:  # the rows stay together, and with the space below
        for cell in table_row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.keep_with_next = True
    # A table has no space of its own below it.
    _add_paragraph(document).paragraph_format.line_spacing = BLOCK_GAP


def _add_figure(document: Any, number: int, figure: Figure) -> None:
    image_paragraph = _add_paragraph(
        document,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        space_before=BLOCK_GAP,
        keep_with_next=True,
    )
    picture = image_paragraph.add_run().add_picture(str(_figure_file(figure.path)), width=_column_width(document))
    if picture.height > MAX_FIGURE_HEIGHT:
        picture.width, picture.height = picture.width * MAX_FIGURE_HEIGHT // picture.height, MAX_FIGURE_HEIGHT
    _bookmark(image_paragraph, f"fig_{number}")
    _add_caption(document, figure_label(number), figure.caption)


def _add_body(document: Any, paper: Paper, section: str) -> None:
    """Add a section's justified paragraphs, each followed by the figures and tables it is the first to mention.

    A line that holds only an equation is printed as one; the numbers run through the whole paper.
    """
    lines = [line.strip() for line in getattr(paper, section).splitlines() if line.strip()]
    figures = [number for number, figure in enumerate(paper.figures, start=1) if figure.section == section]
    tables = list(range(1, len(paper.tables) + 1)) if section == "results" else []
    places = zip(lines, place_after(lines, FIGURE_LABEL, figures), place_after(lines, TABLE_LABEL, tables), strict=True)
    earlier = BODY_SECTIONS[: BODY_SECTIONS.index(section)] if section in BODY_SECTIONS else ()
    equations = sum(bool(equation.display(line)) for name in earlier for line in getattr(paper, name).splitlines())
    indent = INDENT_NONE  # none after the heading or an equation
    for line, figures_here, tables_here in places:
        if formula := equation.display(line):
            equations += 1
            _add_equation(document, formula, equations)
        else:
            _add_paragraph(
                document, line, align=WD_ALIGN_PARAGRAPH.JUSTIFY, first_line_indent=indent, italicize_stats=True
            )
        indent = INDENT_NONE if formula else INDENT
        for number in tables_here:
            _add_table(document, number, paper.tables[number - 1])
        for number in figures_here:
            _add_figure(document, number, paper.figures[number - 1])


def build_document(paper: Paper) -> Any:
    """Build the two-column Word document from the template."""
    document = Document(str(TEMPLATE))
    # Word keeps a comma or a full stop off the start of a Chinese line only when it knows the language.
    for language in document.styles.element.xpath("w:docDefaults//w:lang"):
        language.set(qn("w:eastAsia"), "zh-TW")
    _add_header(document)
    _add_front_matter(document, paper)
    _start_columns(document)

    for name in BODY_SECTIONS:
        # No space above the first heading, so both columns start on the same line.
        _add_heading(document, HEADINGS[name], space_before=NO_SPACE if name == BODY_SECTIONS[0] else BLOCK_GAP)
        _add_body(document, paper, name)

    _add_heading(document, HEADINGS["references"])
    for number, reference in enumerate(paper.references, start=1):
        entry = _add_paragraph(
            document,
            f"[{number}]\t{format_reference(reference)}",
            align=WD_ALIGN_PARAGRAPH.JUSTIFY,
            size=SMALL_SIZE,
            left_indent=REFERENCE_INDENT,
            first_line_indent=-REFERENCE_INDENT,
            space_after=Pt(2),
            parse_italics=True,
        )
        _bookmark(entry, f"ref_{number}")
    _drop_dead_links(document)
    return document


def convert_to_pdf(docx_path: Path, pdf_path: Path) -> None:
    """Convert with Microsoft Word, which also fills the columns, or with LibreOffice when Word is not available."""
    for fill in (True, False):  # not filled, the paper is still complete, with some empty space
        try:
            word_layout.export_pdf(docx_path, pdf_path, fill)
            return
        except Exception as error:  # no Word, or not on Windows
            logger.warning("Word failed (fill the columns: %s): %s", fill, error)
    if platform.system() == "Darwin":  # on Windows docx2pdf takes over, and closes, the Word the user works in
        # docx2pdf fails in many ways when Word is missing; any failure falls through to LibreOffice.
        with contextlib.suppress(Exception):
            from docx2pdf import convert

            convert(str(docx_path), str(pdf_path), keep_active=True)
            if pdf_path.is_file():
                return
    soffice = shutil.which("soffice")
    if soffice is None:
        raise RuntimeError(
            "The PDF cannot be made\nIt needs Microsoft Word or LibreOffice.\nInstall one, then generate it again."
        )
    subprocess.run(  # noqa: S603
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(pdf_path.parent), str(docx_path)], check=True
    )
    if not pdf_path.is_file():
        raise RuntimeError("PDF export failed")


def topic_name(topic: str) -> str:
    """The topic as a file name without its extension."""
    name = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", topic).split())[:MAX_NAME_LENGTH].strip(" .")
    # Windows reserves these names, whatever the extension.
    if not name or re.match(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name):
        name = f"paper {name}".strip()
    return name


def file_name(topic: str, folder: Path) -> str:
    """A name that is free in the folder; a topic exported before gets a number, like "Cats (2)"."""
    name = topic_name(topic)
    candidate, number = name, 1
    while any((folder / f"{candidate}{suffix}").exists() for suffix in (".docx", ".pdf")):
        number += 1
        candidate = f"{name} ({number})"
    return candidate


def old_files(folder: Path) -> list[Path]:
    """The papers before the KEEP_PAPERS latest ones, with the charts and uploads made for them."""
    made: dict[str, float] = {}
    for file in folder.iterdir():
        if file.suffix in PAPER_SUFFIXES:
            made[file.stem] = max(made.get(file.stem, 0), file.stat().st_mtime)
    old = sorted(made, key=lambda name: made[name], reverse=True)[KEEP_PAPERS:]
    if not old:
        return []
    limit = made[old[0]]  # the images of a paper are older than its files, and newer than the paper before
    return [
        file
        for file in folder.iterdir()
        if (file.suffix in PAPER_SUFFIXES and file.stem in old)
        or (WORK_FILE.fullmatch(file.name) and file.stat().st_mtime <= limit)
    ]


def export_paper(paper: Paper, out_dir: str = "output") -> tuple[str, str]:
    """Check the paper, then write Word and PDF files; return (docx path, pdf path)."""
    errors = check_paper(paper)
    if errors:
        raise ValueError("Export blocked: " + "; ".join(errors))
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    name = file_name(paper.topic, folder)
    docx_path, pdf_path = folder / f"{name}.docx", folder / f"{name}.pdf"
    build_document(paper).save(str(docx_path))
    convert_to_pdf(docx_path, pdf_path)
    for file in old_files(folder):
        with contextlib.suppress(OSError):  # open in Word: the next export removes it
            shutil.rmtree(file) if file.is_dir() else file.unlink()
    return str(docx_path), str(pdf_path)
