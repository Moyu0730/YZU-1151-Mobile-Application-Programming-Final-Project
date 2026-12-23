import json

import pytest

from core.paper import SECTIONS, WATERMARK, Author, Figure, Paper, Reference, Table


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
