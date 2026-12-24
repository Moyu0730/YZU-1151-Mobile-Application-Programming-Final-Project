from core.paper import Author, Paper, Reference
from tools.checker import MAX_LENGTH, MIN_LENGTH, check_paper


def make_paper(length: int = 3000) -> Paper:
    return Paper(
        topic="cats",
        title="Cats",
        method="x" * length,
        authors=[Author("Zorblax Quimby", "Institute of Nothing")],
        references=[Reference(["Zorblax Quimby"], 2024, "T", "Journal of Imaginary Results", 1, 1, "1-2")],
    )


def test_passes_a_fictional_paper_of_valid_length() -> None:
    assert check_paper(make_paper()) == []


def test_length_limits_are_inclusive_and_ignore_whitespace() -> None:
    assert check_paper(make_paper(MIN_LENGTH - 5)) != []  # the 4 characters of the title are counted too
    assert check_paper(make_paper(MIN_LENGTH - 4)) == []
    assert check_paper(make_paper(MAX_LENGTH - 4)) == []
    assert check_paper(make_paper(MAX_LENGTH - 3)) != []
    spaced = make_paper()
    spaced.method = " ".join("x" * 3000)
    assert check_paper(spaced) == []


def test_outline_is_not_counted() -> None:
    paper = make_paper(MIN_LENGTH - 10)
    paper.outline = "y" * 500
    assert any("Length" in error for error in check_paper(paper))


def test_blocks_a_real_author() -> None:
    paper = make_paper()
    paper.authors.append(Author("Geoffrey Hinton", "Somewhere"))
    assert check_paper(paper) == ["Real researcher is named: Geoffrey Hinton"]


def test_blocks_a_real_reference_author_in_surname_first_form() -> None:
    paper = make_paper()
    paper.references.append(Reference(["Einstein, A."], 1905, "T", "J", 1, 1, "1-2"))
    assert any("Albert Einstein" in error for error in check_paper(paper))


def test_blocks_a_real_name_in_the_text_but_not_a_different_person() -> None:
    paper = make_paper()
    paper.related_work = "As Alan Turing said"
    assert any("Alan Turing" in error for error in check_paper(paper))
    other = make_paper()
    other.authors.append(Author("Bo Hinton", "Elsewhere"))
    assert check_paper(other) == []
