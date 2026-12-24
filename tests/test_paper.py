import json
from pathlib import Path

import pytest

from core import paper as paper_format
from core.paper import (
    BODY_SECTIONS,
    HEADINGS,
    SECTIONS,
    WATERMARK,
    Author,
    Figure,
    Paper,
    Reference,
    Table,
    figure_caption,
    keywords_line,
    table_caption,
)

INDEX_JS = Path(__file__).resolve().parent.parent / "assets" / "js" / "index.js"


def make_paper() -> Paper:
    return Paper(
        topic="Why cats sit on keyboards",
        title="A Study",
        keywords=["cats", "keyboards", "heat"],
        authors=[Author(name="Ada Fictus", affiliation="Imaginary University")],
        figures=[Figure(caption="Sitting time", path="output/figure_1.png")],
        tables=[Table(caption="Results", headers=["Group", "p"], rows=[["A", "0.01"]])],
        references=[
            Reference(
                authors=["Fictus, A."],
                year=2025,
                title="On warm keys",
                journal="Journal of Imaginary Science",
                volume=3,
                issue=2,
                pages="1-10",
            )
        ],
        reviews={"StrictReviewer": "Needs more cats."},
        retries={"method": 1},
    )


def test_watermark_is_exact_text() -> None:
    assert WATERMARK.encode("unicode_escape").decode() == (
        "\\u672c\\u6587\\u7531 AI \\u552c\\u721b\\u7522\\u751f\\uff0c\\u5167\\u5bb9\\u7d14\\u5c6c\\u865b\\u69cb"
    )


def test_sections_are_paper_fields() -> None:
    paper = Paper(topic="x")
    for name in SECTIONS:
        assert getattr(paper, name) == ""


def test_round_trip_through_json() -> None:
    paper = make_paper()
    restored = Paper.from_dict(json.loads(json.dumps(paper.to_dict())))
    assert restored == paper


def test_defaults_are_not_shared() -> None:
    first, second = Paper(topic="a"), Paper(topic="b")
    first.keywords.append("x")
    assert second.keywords == []


def test_from_dict_rejects_unknown_field() -> None:
    with pytest.raises(TypeError):
        Paper.from_dict({"topic": "x", "unknown": 1})


def test_body_sections_have_headings_in_order() -> None:
    assert set(BODY_SECTIONS) <= set(SECTIONS)
    assert list(HEADINGS) == ["abstract", *BODY_SECTIONS, "references"]


def test_format_lines() -> None:
    assert keywords_line(["a", "b"]) == f"{paper_format.KEYWORDS_LABEL}a{paper_format.LIST_SEPARATOR}b"
    assert figure_caption(1, "x") == f"{paper_format.FIGURE_LABEL} 1{paper_format.CAPTION_GAP}x"
    assert table_caption(2, "y") == f"{paper_format.TABLE_LABEL} 2{paper_format.CAPTION_GAP}y"


def test_web_preview_prints_the_same_strings() -> None:
    script = INDEX_JS.read_text(encoding="utf-8")
    shared = [WATERMARK, *HEADINGS.values(), paper_format.KEYWORDS_LABEL, paper_format.LIST_SEPARATOR]
    shared += [paper_format.FIGURE_LABEL, paper_format.TABLE_LABEL, paper_format.CAPTION_GAP]
    for text in shared:
        assert json.dumps(text) in script, f"assets/js/index.js is missing {json.dumps(text)} from core/paper.py"
    assert f"const BODY_SECTIONS = {json.dumps(list(BODY_SECTIONS))};" in script
