import pytest

from core.paper import Reference
from tools.citation import format_apa_citation, format_reference, sort_references


def make_reference(authors: list[str], year: int = 2024) -> Reference:
    return Reference(authors, year, "A study of nothing", "Journal of Imaginary Results", 12, 3, "45-67")


def test_formats_one_author_in_apa() -> None:
    text = format_reference(make_reference(["Zorblax Quimby"]))
    assert text == "Quimby, Z. (2024). A study of nothing. *Journal of Imaginary Results*, *12*(3), 45\u201367."


def test_joins_two_and_three_authors_with_ampersand() -> None:
    assert format_reference(make_reference(["Ann Lee", "Bo Tan"])).startswith("Lee, A., & Tan, B. (2024)")
    assert format_reference(make_reference(["Ann Lee", "Bo Tan", "Cy Roe"])).startswith(
        "Lee, A., Tan, B., & Roe, C. (2024)"
    )


def test_keeps_surname_given_order_and_chinese_names() -> None:
    assert format_reference(make_reference(["Quimby, Zorblax Q."])).startswith("Quimby, Z. Q. (2024)")
    assert format_reference(make_reference(["\u738b\u5c0f\u660e"])).startswith("\u738b\u5c0f\u660e. (2024)")


def test_lists_19_authors_then_the_last_when_over_20() -> None:
    names = [f"Given{i} Family{i:02d}" for i in range(21)]
    text = format_reference(make_reference(names))
    assert ", . . . Family20, G." in text
    assert "Family18" in text
    assert "Family19" not in text


def test_sorts_by_first_surname_then_year() -> None:
    later = make_reference(["Ann Zed"], 2020)
    earlier = make_reference(["Bo Abe"], 2022)
    same_author = make_reference(["Bo Abe"], 2021)
    assert sort_references([later, earlier, same_author]) == [same_author, earlier, later]


def test_tool_is_named_and_callable() -> None:
    assert format_apa_citation.name == "format_apa_citation"
    assert "Quimby, Z." in format_apa_citation.func(["Zorblax Quimby"], 2024, "T", "J", 1, 2, "3-4")  # type: ignore[misc]


@pytest.mark.parametrize("title", ["Really?", "Wow!", "Done."])
def test_does_not_double_the_title_punctuation(title: str) -> None:
    reference = make_reference(["Ann Lee"])
    reference.title = title
    assert f"{title} *" in format_reference(reference)
