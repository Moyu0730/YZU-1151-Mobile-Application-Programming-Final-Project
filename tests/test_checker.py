import pytest

from core.paper import (
    ABSTRACT_WORDS,
    BODY_SECTIONS,
    KEYWORD_COUNT,
    MIN_REFERENCES,
    TOTAL_WORDS,
    Author,
    Figure,
    Paper,
    Reference,
    Table,
)
from tools.checker import check_paper, count_total_words


def words(count: int, word: str = "word") -> str:
    return " ".join([word] * count)


def make_paper(abstract_words: int = 180, method_words: int = 420) -> Paper:
    return Paper(
        topic="cats",
        title="Quantum Naps in Domestic Cats",
        abstract=words(abstract_words),
        introduction=f"{words(300)} (Alpha, 2023).",
        related_work=f"{words(300)} (Beta & Gamma, 2022).",
        method=words(method_words),
        results=f"{words(300)} (Delta et al., 2021).",
        conclusion=words(300),
        keywords=["cats", "naps", "quantum"],
        authors=[Author("Zorblax Quimby", "Institute of Nothing")],
        figures=[Figure("Cat Nap Curve", "output/figure.png")],
        tables=[Table("Nap Metrics", ["Group", "n", "M", "SD"], [["Cats", "30", "4.20", "1.10"]])],
        references=[
            Reference(["Abe Alpha"], 2023, "First", "Journal of Imaginary Results", 1, 1, "1-10"),
            Reference(["Bo Beta", "Cy Gamma"], 2022, "Second", "Journal of Imaginary Results", 2, 1, "11-20"),
            Reference(
                ["Dee Delta", "Eli Echo", "Fay Fox"], 2021, "Third", "Journal of Imaginary Results", 3, 1, "21-30"
            ),
        ],
    )


def test_passes_a_valid_apa_paper() -> None:
    assert check_paper(make_paper()) == []


@pytest.mark.parametrize("section", ["title", "abstract", *BODY_SECTIONS])
def test_requires_title_abstract_and_every_body_section(section: str) -> None:
    paper = make_paper()
    setattr(paper, section, "   ")
    assert any(section.replace("_", " ") in error for error in check_paper(paper))


def test_enforces_abstract_word_limits() -> None:
    min_abstract, max_abstract = ABSTRACT_WORDS
    assert any("Abstract" in error for error in check_paper(make_paper(abstract_words=min_abstract - 1)))
    assert check_paper(make_paper(abstract_words=min_abstract)) == []
    assert check_paper(make_paper(abstract_words=max_abstract)) == []
    assert any("Abstract" in error for error in check_paper(make_paper(abstract_words=max_abstract + 1)))


def test_enforces_total_word_limits_and_excludes_outline() -> None:
    min_total, max_total = TOTAL_WORDS
    base = make_paper(abstract_words=200, method_words=10)
    fixed_words = count_total_words(base) - 10

    short = make_paper(abstract_words=200, method_words=min_total - fixed_words - 1)
    short.outline = words(500)
    assert any("Total length" in error for error in check_paper(short))
    assert check_paper(make_paper(abstract_words=200, method_words=min_total - fixed_words)) == []
    assert check_paper(make_paper(abstract_words=200, method_words=max_total - fixed_words)) == []
    assert any(
        "Total length" in error
        for error in check_paper(make_paper(abstract_words=200, method_words=max_total - fixed_words + 1))
    )


def test_enforces_keyword_figure_table_and_reference_counts() -> None:
    min_keywords, max_keywords = KEYWORD_COUNT
    few_keywords = make_paper()
    few_keywords.keywords = ["cats"] * (min_keywords - 1)
    assert any("Keyword count" in error for error in check_paper(few_keywords))

    many_keywords = make_paper()
    many_keywords.keywords = ["cats"] * (max_keywords + 1)
    assert any("Keyword count" in error for error in check_paper(many_keywords))

    no_figure = make_paper()
    no_figure.figures = []
    assert any("figure" in error.lower() for error in check_paper(no_figure))

    blank_figure_caption = make_paper()
    blank_figure_caption.figures[0].caption = " "
    assert any("figure" in error.lower() and "caption" in error.lower() for error in check_paper(blank_figure_caption))

    no_table = make_paper()
    no_table.tables = []
    assert any("table" in error.lower() for error in check_paper(no_table))

    blank_table_caption = make_paper()
    blank_table_caption.tables[0].caption = ""
    assert any("table" in error.lower() and "caption" in error.lower() for error in check_paper(blank_table_caption))

    few_references = make_paper()
    few_references.references = few_references.references[: MIN_REFERENCES - 1]
    assert any("Reference count" in error for error in check_paper(few_references))


def test_checks_in_text_citations_and_references_both_ways() -> None:
    unmatched = make_paper()
    unmatched.introduction += " (Ghost, 2024)"
    assert any("Ghost, 2024" in error for error in check_paper(unmatched))

    uncited = make_paper()
    uncited.references.append(Reference(["Orin Vale"], 2024, "Fourth", "Journal of Imaginary Results", 4, 1, "31-40"))
    assert any("Vale (2024)" in error for error in check_paper(uncited))

    narrative = make_paper()
    narrative.introduction = f"{words(300)} Alpha (2023) observed naps."
    assert check_paper(narrative) == []

    multi = make_paper()
    multi.introduction = f"{words(300)} (Alpha, 2023; Beta & Gamma, 2022)."
    multi.related_work = words(300)
    assert check_paper(multi) == []


def test_blocks_real_researchers_in_authors_references_and_introduction() -> None:
    real_author = make_paper()
    real_author.authors.append(Author("Geoffrey Hinton", "Somewhere"))
    assert check_paper(real_author) == ["Real researcher is named: Geoffrey Hinton"]

    real_reference = make_paper()
    real_reference.references.append(Reference(["Einstein, A."], 1905, "T", "J", 1, 1, "1-2"))
    real_reference.related_work += " (Einstein, 1905)"
    assert any("Albert Einstein" in error for error in check_paper(real_reference))

    in_introduction = make_paper()
    in_introduction.introduction += " As Alan Turing said."
    assert any("Alan Turing" in error for error in check_paper(in_introduction))

    different_person = make_paper()
    different_person.authors.append(Author("Bo Hinton", "Elsewhere"))
    assert check_paper(different_person) == []


def test_requires_title_case_titles_and_captions() -> None:
    paper = make_paper()
    paper.title = "Quantum Naps In Domestic Cats"
    paper.figures[0].caption = "cat nap curve"
    paper.tables[0].caption = "Nap Metrics Of Cats"
    assert [error for error in check_paper(paper) if "title case" in error] == [
        "Title must be in title case: Quantum Naps in Domestic Cats",
        "Figure 1 caption must be in title case: Cat Nap Curve",
        "Table 1 caption must be in title case: Nap Metrics of Cats",
    ]
