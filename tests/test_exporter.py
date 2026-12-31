import os
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.shared import Cm, Pt
from PIL import Image

from core import equation
from core.paper import (
    HEADINGS,
    KEYWORDS_LABEL,
    MIN_REFERENCES,
    WATERMARK,
    Author,
    Figure,
    Paper,
    Reference,
    Table,
    figure_label,
    keywords_line,
    links,
    mentioned,
    table_label,
)
from tools import exporter, word_layout
from tools.exporter import build_document, capitals, export_paper


def make_png(path: Path) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + chunk(b"IEND", b"")
    )


def words(count: int, word: str = "word") -> str:
    return " ".join([word] * count)


@pytest.fixture
def paper(tmp_path: Path) -> Paper:
    make_png(tmp_path / "figure.png")
    return Paper(
        topic="cats",
        title="Cats and Quantum Naps",
        abstract=f"{words(180)} We found p < .001.",
        introduction=f"Opening introduction paragraph {words(295)} [1].",
        related_work=f"Related studies {words(295)} [2], [3].",
        method=words(420),
        results=f"The effect was significant, t(58) = 4.12, p < .001, M = 52.30, SD = 8.10, n = 30. "
        f"{words(285)} [4]\u2013[{MIN_REFERENCES}]; see Figure 1, Table 1 and Figure 9.",
        conclusion=words(300),
        keywords=["cats", "naps", "quantum"],
        authors=[
            Author("Zorblax Quimby", "Institute of Nothing"),
            Author("Ada Fictus", "Department of Whimsy"),
            Author("Orin Vale", "Institute of Nothing"),
        ],
        figures=[Figure("A Cat Napping", str(tmp_path / "figure.png"))],
        tables=[Table("Nap Metrics", ["Group", "n", "M", "SD"], [["Cats", "30", "52.30", "8.10"]])],
        references=[
            Reference(["Zed Zeta", "Eli Echo"], 2021, "First", "Journal of Imaginary Results", 3, 1, "21-30"),
            *(
                Reference(["Bo Beta"], 2010 + number, f"Work {number}", "Journal of Imaginary Results", 2, 1, "1-2")
                for number in range(2, MIN_REFERENCES + 1)
            ),
        ],
    )


def no_word(*_: object) -> None:
    raise RuntimeError("no Word")


@pytest.fixture
def fake_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exporter, "convert_to_pdf", lambda docx, pdf: pdf.write_bytes(b"%PDF"))


@pytest.mark.usefixtures("fake_pdf")
def test_exports_docx_and_pdf(paper: Paper, tmp_path: Path) -> None:
    docx_path, pdf_path = export_paper(paper, str(tmp_path / "out"))
    assert Path(docx_path).is_file()
    assert Path(pdf_path).is_file()
    assert docx_path.endswith(".docx")
    assert pdf_path.endswith(".pdf")


@pytest.mark.usefixtures("fake_pdf")
def test_header_carries_left_watermark_and_right_page_number_at_9_pt(paper: Paper, tmp_path: Path) -> None:
    document = Document(export_paper(paper, str(tmp_path / "out"))[0])
    for section in document.sections:
        assert not section.different_first_page_header_footer
        header = section.header.paragraphs[0]
        assert header.alignment == WD_ALIGN_PARAGRAPH.LEFT
        assert header.text.startswith(WATERMARK)
        assert next(str(run.font.color.rgb) for run in header.runs if run.text.strip()) == "A6A6A6"
        assert "\t" in header.text
        assert "PAGE" in header._element.xml
        assert all(run.font.size == Pt(9) for run in header.runs)
        assert document.styles["Header"].element.find(qn("w:pPr")).find(qn("w:tabs")) is None, "a center tab moves it"


@pytest.mark.usefixtures("fake_pdf")
def test_front_matter_formats_title_authors_and_affiliations(paper: Paper, tmp_path: Path) -> None:
    document = Document(export_paper(paper, str(tmp_path / "out"))[0])
    paragraphs = [item for item in document.paragraphs if item.text.strip()]
    assert paragraphs[0].text == paper.title
    assert paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert paragraphs[0].runs[0].font.size == Pt(20)
    assert paragraphs[0].runs[0].bold is True
    assert paragraphs[0].style is not None
    assert not paragraphs[0].style.element.xpath(".//w:pBdr"), "there is no rule under the title"

    author_line = paragraphs[1]
    assert author_line.alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert author_line.text == "Zorblax Quimby1, Ada Fictus2, and Orin Vale1"
    superscripts = [run.text for run in author_line.runs if run.font.superscript]
    assert superscripts == ["1", "2", "1"]

    assert paragraphs[2].text == "1Institute of Nothing"
    assert paragraphs[3].text == "2Department of Whimsy"

    two_authors = paper
    two_authors.authors = [
        Author("Zorblax Quimby", "Institute of Nothing"),
        Author("Ada Fictus", "Institute of Nothing"),
    ]
    two_doc = build_document(two_authors)
    two_non_empty = [item.text for item in two_doc.paragraphs if item.text.strip()]
    assert two_non_empty[1] == "Zorblax Quimby and Ada Fictus"
    assert two_non_empty[2] == "Institute of Nothing"


@pytest.mark.usefixtures("fake_pdf")
def test_puts_the_text_in_two_columns_under_a_full_width_abstract(paper: Paper, tmp_path: Path) -> None:
    document = Document(export_paper(paper, str(tmp_path / "out"))[0])
    front, text = document.sections
    assert front._sectPr.find(qn("w:cols")).get(qn("w:num")) in (None, "1")
    assert text._sectPr.find(qn("w:cols")).get(qn("w:num")) == "2"
    assert text.start_type == WD_SECTION.CONTINUOUS

    paragraphs = document.paragraphs
    texts = [item.text for item in paragraphs]
    keywords = texts.index(keywords_line(paper.keywords))
    assert paragraphs[keywords].runs[0].text == KEYWORDS_LABEL
    assert paragraphs[keywords].runs[0].bold is True
    assert all(run.italic for run in paragraphs[keywords].runs)
    assert paragraphs[keywords]._p.xpath("./w:pPr/w:pBdr/w:bottom")
    assert paragraphs[keywords + 1]._p.xpath("./w:pPr/w:sectPr"), "the columns start right after the keywords"
    assert texts[keywords + 2] == HEADINGS["introduction"]
    assert paragraphs[keywords + 2].paragraph_format.space_before == 0, "both columns start on the same line"
    assert texts[keywords + 3].startswith("Opening introduction paragraph")


@pytest.mark.usefixtures("fake_pdf")
def test_flows_headings_and_justified_text_without_page_breaks(paper: Paper, tmp_path: Path) -> None:
    paper.introduction += "\nSecond paragraph."
    document = Document(export_paper(paper, str(tmp_path / "out"))[0])
    paragraphs = document.paragraphs
    texts = [item.text for item in paragraphs]
    assert texts.count(paper.title) == 1
    assert not any(item.paragraph_format.page_break_before for item in paragraphs)

    headings = [item for item in paragraphs if item.style is not None and item.style.name == "Heading 1"]
    assert [item.text for item in headings] == list(HEADINGS.values())
    for heading in headings:
        assert heading.alignment == WD_ALIGN_PARAGRAPH.LEFT
        assert heading.runs[0].bold is True
        assert heading.runs[0].font.size == Pt(12)

    first = next(item for item in paragraphs if item.text.startswith("Opening introduction paragraph"))
    second = paragraphs[texts.index("Second paragraph.")]
    for item in (first, second):
        assert item.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
        assert item.paragraph_format.line_spacing == 1.0
        assert item.runs[0].font.size == Pt(10)
    assert first.paragraph_format.first_line_indent == Cm(0)
    assert second.paragraph_format.first_line_indent == pytest.approx(Cm(0.4), abs=1000)


def printed(math: BaseOxmlElement) -> str:
    return "".join(node.text for node in math.iter(qn("m:t")))


@pytest.mark.usefixtures("fake_pdf")
def test_formats_figures_tables_stats_and_references(paper: Paper, tmp_path: Path) -> None:
    document = Document(export_paper(paper, str(tmp_path / "out"))[0])
    paragraphs = document.paragraphs
    texts = [item.text for item in paragraphs]

    results_paragraph = next(item for item in paragraphs if item.text.startswith("The effect was significant"))
    symbols = [printed(math) for math in results_paragraph._p.findall(qn("m:oMath"))]
    assert symbols == ["t(58)=4.12", "p<.001", "M=52.30", "SD=8.10", "n=30"]

    figure_caption = texts.index(f"{figure_label(1)}. A Cat Napping")
    assert paragraphs[figure_caption].runs[0].text == "Figure 1. "
    assert [run.italic for run in paragraphs[figure_caption].runs] == [True, False]
    assert not any(run.bold for run in paragraphs[figure_caption].runs)
    assert paragraphs[figure_caption].alignment == WD_ALIGN_PARAGRAPH.CENTER, "it fits on one line"
    assert "drawing" in paragraphs[figure_caption - 1]._element.xml, "the caption is below the figure"
    assert len(document.inline_shapes) == 1
    assert document.inline_shapes[0].width == pytest.approx(Cm(8.2), abs=Cm(0.05)), "one column wide"

    table_caption = paragraphs[texts.index(f"{table_label(1)}. Nap Metrics")]
    assert table_caption._p.getnext() is document.tables[0]._tbl, "the caption is above the table"
    assert table_caption.paragraph_format.keep_with_next, "never apart from the table"
    assert len(document.tables) == 1

    table = document.tables[0]
    table_borders = table._tbl.tblPr.find(qn("w:tblBorders"))
    assert table_borders is not None
    assert table_borders.find(qn("w:top")).get(qn("w:val")) == "single"
    assert table_borders.find(qn("w:bottom")).get(qn("w:val")) == "single"
    assert table_borders.find(qn("w:left")).get(qn("w:val")) == "none"
    assert table_borders.find(qn("w:right")).get(qn("w:val")) == "none"
    assert table_borders.find(qn("w:insideV")).get(qn("w:val")) == "none"
    header_symbols = [len(cell._tc.findall(f".//{qn('m:oMath')}")) for cell in table.rows[0].cells]
    assert header_symbols == [0, 1, 1, 1]

    references_index = texts.index(HEADINGS["references"])
    reference_paragraphs = paragraphs[references_index + 1 :]
    assert reference_paragraphs[0].text.startswith("[1]\tZ. Zeta and E. Echo, \u201cFirst,\u201d Journal of")
    assert [item.text.split("\t")[0] for item in reference_paragraphs] == [
        f"[{number}]" for number in range(1, MIN_REFERENCES + 1)
    ]
    assert reference_paragraphs[0].paragraph_format.left_indent == pytest.approx(Cm(0.65), abs=1000)
    assert reference_paragraphs[0].paragraph_format.first_line_indent == pytest.approx(-Cm(0.65), abs=1000)
    assert any(run.italic and "Journal of Imaginary Results" in run.text for run in reference_paragraphs[0].runs)


def test_capitals_keep_the_symbols() -> None:
    text = "As Figures 1 and 2 show, Cohen's d=1.2, t(58)=4.12, p<.001 for $M_t$ per t test [1].\n$$S=a/b$$"
    printed_text = capitals(text)
    assert printed_text == (
        "AS FIGURES 1 AND 2 SHOW, COHEN'S d=1.2, t(58)=4.12, p<.001 FOR $M_t$ PER t TEST [1].\n$$S=a/b$$"
    )
    assert [name for _, _, name in links(printed_text)] == [name for _, _, name in links(text)]
    assert mentioned(printed_text, "Figure") == {1, 2}
    assert capitals(printed_text) == printed_text


def test_a_link_takes_its_word_along() -> None:
    text = "Figure 3, Figures 1 and 2, Table 1, Equation (2) [4], [5, 7\u20139] of [0, 10]"
    found = [(text[start:end], name) for start, end, name in links(text)]
    assert found == [
        ("Figure 3", "fig_3"), ("Figures 1", "fig_1"), ("2", "fig_2"), ("Table 1", "tab_1"),
        ("Equation (2)", "eq_2"), ("[4]", "ref_4"), ("[5", "ref_5"), ("7", "ref_7"), ("9]", "ref_9"),
    ]  # fmt: skip


@pytest.mark.usefixtures("fake_pdf")
def test_numbers_link_to_their_target(paper: Paper, tmp_path: Path) -> None:
    paper.method = f"$$S=a/b$$\nas in Equation (1).\n{paper.method}"
    body = Document(export_paper(paper, str(tmp_path / "out"))[0]).element.body
    marks = [mark.get(qn("w:name")) for mark in body.iter(qn("w:bookmarkStart"))]
    links = [
        ("".join(node.text for node in link.iter(qn("w:t"))), link.get(qn("w:anchor")))
        for link in body.iter(qn("w:hyperlink"))
    ]
    assert len(set(marks)) == len(marks)
    assert links == [
        ("[1]", "ref_1"), ("[2]", "ref_2"), ("[3]", "ref_3"), ("Equation (1)", "eq_1"), ("[4]", "ref_4"),
        (f"[{MIN_REFERENCES}]", f"ref_{MIN_REFERENCES}"), ("Figure 1", "fig_1"), ("Table 1", "tab_1"),
    ]  # fmt: skip
    assert {name for _, name in links} <= set(marks), "Figure 9 does not exist, so it is no link"


@pytest.mark.usefixtures("fake_pdf")
def test_shrinks_a_tall_figure_to_fit_the_page(paper: Paper, tmp_path: Path) -> None:
    Image.new("RGB", (100, 500)).save(paper.figures[0].path)
    shape = Document(export_paper(paper, str(tmp_path / "out"))[0]).inline_shapes[0]
    assert shape.height == Cm(9)
    assert shape.width == pytest.approx(Cm(1.8), abs=1000), "the proportions are kept"


@pytest.mark.usefixtures("fake_pdf")
def test_blocked_paper_exports_nothing(paper: Paper, tmp_path: Path) -> None:
    paper.method = "short"
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="Export blocked"):
        export_paper(paper, str(out))
    assert not out.exists()


@pytest.mark.usefixtures("fake_pdf")
def test_missing_figure_raises(paper: Paper, tmp_path: Path) -> None:
    paper.figures[0].path = str(tmp_path / "missing.png")
    with pytest.raises(FileNotFoundError):
        export_paper(paper, str(tmp_path / "out"))


def test_failed_layout_exports_as_it_is_and_leaves_the_word_of_the_user_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_export(docx: Path, pdf: Path, fill: bool) -> None:
        if fill:
            raise RuntimeError("layout failed")
        pdf.write_bytes(b"%PDF")

    monkeypatch.setattr(word_layout, "export_pdf", fake_export)
    monkeypatch.setattr("docx2pdf.convert", lambda *args, **options: pytest.fail("closes the Word of the user"))
    exporter.convert_to_pdf(tmp_path / "a.docx", tmp_path / "a.pdf")
    assert (tmp_path / "a.pdf").is_file()


def test_pdf_falls_back_to_soffice_when_word_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(command: list[str], check: bool) -> None:
        calls.append(command)
        (tmp_path / "a.pdf").write_bytes(b"%PDF")

    monkeypatch.setattr(word_layout, "export_pdf", no_word)
    monkeypatch.setattr("docx2pdf.convert", lambda *args: (_ for _ in ()).throw(RuntimeError("no Word")))
    monkeypatch.setattr(shutil, "which", lambda name: "soffice")
    monkeypatch.setattr(subprocess, "run", fake_run)
    exporter.convert_to_pdf(tmp_path / "a.docx", tmp_path / "a.pdf")
    assert calls[0][:4] == ["soffice", "--headless", "--convert-to", "pdf"]


def test_pdf_raises_when_no_converter_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(word_layout, "export_pdf", no_word)
    monkeypatch.setattr("docx2pdf.convert", lambda *args: (_ for _ in ()).throw(RuntimeError("no Word")))
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="Word or LibreOffice"):
        exporter.convert_to_pdf(tmp_path / "a.docx", tmp_path / "a.pdf")


@pytest.mark.usefixtures("fake_pdf")
def test_prints_each_figure_after_its_section(paper: Paper, tmp_path: Path) -> None:
    paper.figures.insert(0, Figure("Flowchart of the Study Procedure", paper.figures[0].path, section="method"))
    texts = [item.text for item in Document(export_paper(paper, str(tmp_path / "out"))[0]).paragraphs]

    flowchart = texts.index(f"{figure_label(1)}. Flowchart of the Study Procedure")
    chart = texts.index(f"{figure_label(2)}. A Cat Napping")
    assert texts.index(HEADINGS["method"]) < flowchart < texts.index(HEADINGS["results"]) < chart


@pytest.mark.usefixtures("fake_pdf")
def test_prints_a_figure_after_the_paragraph_that_mentions_it(paper: Paper, tmp_path: Path) -> None:
    paper.results = f"Figure 1 shows the naps.\nTable 1 agrees.\n{paper.results}"
    paper.tables[0].caption = "Nap Metrics of the Cats That Agreed to Take Part in the Study"
    paragraphs = Document(export_paper(paper, str(tmp_path / "out"))[0]).paragraphs
    texts = [item.text for item in paragraphs]

    start = texts.index("Figure 1 shows the naps.")
    assert texts[start + 1 : start + 4] == ["", "Figure 1. A Cat Napping", "Table 1 agrees."]  # "" holds the image
    assert texts[start + 4].startswith("Table 1. ")
    assert paragraphs[start + 4].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY, "it takes two lines"


@pytest.mark.usefixtures("fake_pdf")
def test_prints_equations(paper: Paper, tmp_path: Path) -> None:
    paper.method = (
        "The score is\n$$S=100*(a-b)/sqrt(c_1^2)$$\nwhere $c_1^2$ is a square, M=5, t(9.5)=\u22121.2 of $(a+b)/2$.\n"
        "$$a+$$\n" + paper.method
    )
    paper.results = f"$$t=a/b$$\n{paper.results}"
    document = Document(export_paper(paper, str(tmp_path / "out"))[0])

    maths = document.element.body.findall(f".//{qn('m:oMathPara')}")

    assert [printed(math) for math in maths] == [
        "S=100\u00d7a\u2212bc12#(1)",
        "t=ab#(2)",
    ]
    assert [len(list(maths[0].iter(qn(f"m:{tag}")))) for tag in ("f", "rad", "sSubSup")] == [1, 1, 1]
    fonts = [font.get(qn("w:ascii")) for font in maths[0].findall(f".//{qn('m:ctrlPr')}//{qn('w:rFonts')}")]
    assert fonts == ["Cambria Math"] * 3, "brackets, roots and lines grow with their content only in the math font"
    text = next(item for item in document.paragraphs if item.text.startswith("where"))
    assert text.text == "where  is a square, ,  of ."
    symbols = text._p.findall(qn("m:oMath"))
    assert [printed(math) for math in symbols] == ["c12", "M=5", "t(9.5)=\u22121.2", "a+b/2"]  # Word draws the ( )
    assert len(symbols[0].findall(qn("m:sSubSup"))) == 1
    assert not symbols[3].findall(qn("m:f")), "a fraction in a sentence stays on its line"
    assert text.paragraph_format.first_line_indent == 0
    assert "a+" in [item.text for item in document.paragraphs]  # one that cannot be read stays as text


@pytest.mark.parametrize(("text", "lines"), [("(a+b)", 1), ("(a+b/c)", 2), ("((a/b+c/d)/e)", 3), ("(sqrt(a/b))", 2)])
def test_brackets_grow_with_the_fraction_in_them(text: str, lines: int) -> None:
    brackets = exporter._math_nodes(equation.parse(text))[0]
    spacing = [item.get(qn("m:val")) for item in brackets.iter(qn("m:rSp"))]
    assert spacing == ([str(lines * 13 * 20)] if lines > 1 else [])


def test_statistical_symbols_without_a_sign_are_italic() -> None:
    text = "One SD (n per group). Cohen\u2019s d was large, p \u2264 .05, the p value held in a t test; a lone d not."
    assert [match.group() for match in exporter.STAT_SYMBOL.finditer(text)] == ["SD", "n", "d", "p", "p", "t"]
    text = "\u70bat(58)=4.12\uff0c\u5176 p \u503c\u8207 t \u6aa2\u5b9a"  # the same in Chinese
    assert [match.group() for match in exporter.STAT_SYMBOL.finditer(text)] == ["t", "p", "t"]


@pytest.mark.parametrize(
    ("topic", "name"),
    [
        ("Why cats sit on warm laptops", "Why cats sit on warm laptops"),
        ('Cats: "why/how"?  v1.5 ...', "Cats why how v1.5"),
        ("\u8c93\u8207\u7b46\u96fb", "\u8c93\u8207\u7b46\u96fb"),
        ("con", "paper con"),
        ("???", "paper"),
    ],
)
def test_file_name(topic: str, name: str, tmp_path: Path) -> None:
    assert exporter.file_name(topic, tmp_path) == name
    (tmp_path / f"{name}.pdf").touch()
    assert exporter.file_name(topic, tmp_path) == f"{name} (2)"


@pytest.mark.usefixtures("fake_pdf")
def test_keeps_the_latest_three_papers(paper: Paper, tmp_path: Path) -> None:
    folder = tmp_path / "out"
    folder.mkdir()
    for run in range(4):  # in every run the images are made first, then the paper
        chart, uploads = folder / f"chart_{run:032x}.png", folder / f"{run:032x}"
        uploads.mkdir()
        (uploads / "figure_1.png").touch()
        files = [chart, uploads, folder / f"Old {run}.docx", folder / f"Old {run}.pdf"]
        for step, file in enumerate(files):
            if file != uploads:
                file.touch()
            os.utime(file, (run * 100 + step + 1,) * 2)
    for name in ("notes.txt", "my photo.png"):  # not made by a run
        (folder / name).touch()
        os.utime(folder / name, (1, 1))

    export_paper(paper, str(folder))
    left = {file.name for file in folder.iterdir()}
    kept = {f"Old {run}{suffix}" for run in (2, 3) for suffix in (".docx", ".pdf")}
    images = {name for run in (2, 3) for name in (f"chart_{run:032x}.png", f"{run:032x}")}
    assert left == {"cats.docx", "cats.pdf", "notes.txt", "my photo.png"} | kept | images


@pytest.mark.usefixtures("fake_pdf")
def test_files_are_named_after_the_topic(paper: Paper, tmp_path: Path) -> None:
    first, second = export_paper(paper, str(tmp_path / "out")), export_paper(paper, str(tmp_path / "out"))
    assert [Path(path).name for path in first] == [f"{paper.topic}.docx", f"{paper.topic}.pdf"]
    assert [Path(path).name for path in second] == [f"{paper.topic} (2).docx", f"{paper.topic} (2).pdf"]


@pytest.mark.usefixtures("fake_pdf")
def test_title_and_headings_are_not_hyphenated(paper: Paper, tmp_path: Path) -> None:
    for item in Document(export_paper(paper, str(tmp_path / "out"))[0]).paragraphs:
        kept_whole = item._p.pPr is not None and item._p.pPr.find(qn("w:suppressAutoHyphens")) is not None
        assert kept_whole == (item.style is not None and item.style.name in ("Title", "Heading 1"))


@pytest.mark.usefixtures("fake_pdf")
def test_table_rows_stay_together(paper: Paper, tmp_path: Path) -> None:
    table = Document(export_paper(paper, str(tmp_path / "out"))[0]).tables[0]
    kept = [all(cell.paragraphs[0].paragraph_format.keep_with_next for cell in row.cells) for row in table.rows]
    assert kept == [True] * len(table.rows), "no row goes to the next column alone"
