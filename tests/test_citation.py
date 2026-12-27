import pytest

from core.paper import Paper, Reference
from tools.citation import cited_numbers, format_ieee_citation, format_reference, number_citations


def make_reference(authors: list[str], year: int = 2024) -> Reference:
    return Reference(authors, year, "A study of nothing", "Journal of Imaginary Results", 12, 3, "45-67")


def test_formats_one_author_in_ieee() -> None:
    text = format_reference(make_reference(["Zorblax Quimby"]))
    assert text == (
        "Z. Quimby, \u201cA study of nothing,\u201d *Journal of Imaginary Results*, "
        "vol. 12, no. 3, pp. 45\u201367, 2024."
    )


@pytest.mark.parametrize(
    ("authors", "text"),
    [
        (["Ann Lee", "Bo Tan"], "A. Lee and B. Tan, "),
        (["Ann Lee", "Bo Tan", "Cy Roe"], "A. Lee, B. Tan, and C. Roe, "),
        (["Quimby, Zorblax Q."], "Z. Q. Quimby, "),
        (["Lee, A.-B."], "A.-B. Lee, "),
        (["\u738b\u5c0f\u660e"], "\u738b\u5c0f\u660e, "),
        ([f"Given{i} Family{i}" for i in range(7)], "G. Family0 *et al.*, "),
    ],
)
def test_formats_the_authors(authors: list[str], text: str) -> None:
    assert format_reference(make_reference(authors)).startswith(f"{text}\u201c")


@pytest.mark.parametrize(("title", "printed"), [("Really?", "Really?"), ("Wow!", "Wow!"), ("Done.", "Done,")])
def test_ends_the_title_once(title: str, printed: str) -> None:
    reference = make_reference(["Ann Lee"])
    reference.title = title
    assert f"\u201c{printed}\u201d *" in format_reference(reference)


def test_tool_is_named_and_callable() -> None:
    assert format_ieee_citation.name == "format_ieee_citation"
    assert "Z. Quimby" in format_ieee_citation.func(["Zorblax Quimby"], 2024, "T", "J", 1, 2, "3-4")  # type: ignore[misc]


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("[4]", [4]),
        ("[1], [3]", [1, 3]),
        ("[1, 3]", [1, 3]),
        ("[2]\u2013[5]", [2, 3, 4, 5]),
        ("[1, 3\u20135]", [1, 3, 4, 5]),
    ],
)
def test_reads_citations(text: str, numbers: list[int]) -> None:
    assert cited_numbers(text) == numbers


def test_numbers_references_by_first_citation() -> None:
    paper = Paper(
        topic="cats",
        introduction="Naps matter [5]. Lee and Tan [2] agree [2, 5].",
        related_work="Others differ [1], [2], [5]; see [1]-[3], on a scale of [0, 10].",
        references=[make_reference(["Ann Lee"], year) for year in (2001, 2002, 2003, 2004, 2005)],
    )
    numbered = number_citations(paper)
    assert numbered.introduction == "Naps matter [1]. Lee and Tan [2] agree [1, 2]."
    assert numbered.related_work == "Others differ [1\u20133]; see [2\u20134], on a scale of [0, 10]."
    assert [item.year for item in numbered.references] == [2005, 2002, 2001, 2003], "the uncited one is left out"
    assert number_citations(numbered) == numbered
    assert paper.references[0].year == 2001, "the input stays as it is"
