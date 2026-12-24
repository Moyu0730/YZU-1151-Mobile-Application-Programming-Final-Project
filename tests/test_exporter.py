import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest
from docx import Document

from core.paper import WATERMARK, Author, Figure, Paper, Reference, Table
from tools import exporter
from tools.exporter import export_paper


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


@pytest.fixture
def paper(tmp_path: Path) -> Paper:
    make_png(tmp_path / "figure.png")
    return Paper(
        topic="cats",
        title="Cats and Quantum Naps",
        abstract="Abstract text",
        related_work="Related text",
        method="m" * 2500,
        results="Results text",
        conclusion="Conclusion text",
        keywords=["cats", "naps", "quantum"],
        authors=[Author("Zorblax Quimby", "Institute of Nothing")],
        figures=[Figure("A cat", str(tmp_path / "figure.png"))],
        tables=[Table("Naps", ["Group", "n"], [["Cats", "30"]])],
        references=[
            Reference(["Zed Zeta"], 2022, "Second", "Journal of Imaginary Results", 2, 1, "1-2"),
            Reference(["Abe Alpha"], 2023, "First", "Journal of Imaginary Results", 1, 1, "3-4"),
        ],
    )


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
def test_every_section_header_carries_the_watermark(paper: Paper, tmp_path: Path) -> None:
    document = Document(export_paper(paper, str(tmp_path / "out"))[0])
    assert all(
        not section.different_first_page_header_footer and section.header.paragraphs[0].text == WATERMARK
        for section in document.sections
    )


@pytest.mark.usefixtures("fake_pdf")
def test_follows_the_paper_format(paper: Paper, tmp_path: Path) -> None:
    document = Document(export_paper(paper, str(tmp_path / "out"))[0])
    texts = [item.text for item in document.paragraphs]
    headings = [text for text in texts if text[:2] in {"1.", "2.", "3.", "4."} or text in {"Abstract", "References"}]
    assert headings == ["Abstract", "1. Related Work", "2. Method", "3. Results", "4. Conclusion", "References"]
    assert "Table 1. Naps" in texts
    assert "Figure 1. A cat" in texts
    assert len(document.inline_shapes) == 1
    assert len(document.tables) == 1
    assert texts.index("Table 1. Naps") < texts.index("Figure 1. A cat")
    assert texts[-2].startswith("Alpha, A.")
    assert texts[-1].startswith("Zeta, Z.")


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


def test_pdf_falls_back_to_soffice_when_word_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(command: list[str], check: bool) -> None:
        calls.append(command)
        (tmp_path / "a.pdf").write_bytes(b"%PDF")

    monkeypatch.setattr("docx2pdf.convert", lambda *args: (_ for _ in ()).throw(RuntimeError("no Word")))
    monkeypatch.setattr(shutil, "which", lambda name: "soffice")
    monkeypatch.setattr(subprocess, "run", fake_run)
    exporter.convert_to_pdf(tmp_path / "a.docx", tmp_path / "a.pdf")
    assert calls[0][:4] == ["soffice", "--headless", "--convert-to", "pdf"]


def test_pdf_raises_when_no_converter_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docx2pdf.convert", lambda *args: (_ for _ in ()).throw(RuntimeError("no Word")))
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="Word or LibreOffice"):
        exporter.convert_to_pdf(tmp_path / "a.docx", tmp_path / "a.pdf")
