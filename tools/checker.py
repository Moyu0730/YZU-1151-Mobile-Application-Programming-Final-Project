"""Export gate: enforce README Paper Format content rules and block real researchers."""

import re

from core.paper import (
    ABSTRACT_WORDS,
    BODY_SECTIONS,
    HAN,
    KEYWORD_COUNT,
    MIN_REFERENCES,
    TOTAL_WORDS,
    Paper,
    title_case,
)
from tools.citation import CITATION, cited_numbers, split_name

MIN_BARE_SURNAME = 4
PRINTED_SECTIONS = ("title", "abstract", *BODY_SECTIONS)

# (given name, surname) of well-known real researchers; a fictional paper must never name them.
REAL_RESEARCHERS = (
    ("Albert", "Einstein"),
    ("Isaac", "Newton"),
    ("Marie", "Curie"),
    ("Charles", "Darwin"),
    ("Stephen", "Hawking"),
    ("Alan", "Turing"),
    ("Richard", "Feynman"),
    ("Niels", "Bohr"),
    ("Max", "Planck"),
    ("Galileo", "Galilei"),
    ("Nikola", "Tesla"),
    ("Sigmund", "Freud"),
    ("Carl", "Sagan"),
    ("Geoffrey", "Hinton"),
    ("Yann", "LeCun"),
    ("Yoshua", "Bengio"),
    ("Andrew", "Ng"),
    ("Fei-Fei", "Li"),
    ("Demis", "Hassabis"),
    ("Ilya", "Sutskever"),
    ("Claude", "Shannon"),
    ("John", "McCarthy"),
    ("Marvin", "Minsky"),
    ("Donald", "Knuth"),
    ("Judea", "Pearl"),
    ("Daniel", "Kahneman"),
    ("Noam", "Chomsky"),
    ("Jane", "Goodall"),
    ("Linus", "Torvalds"),
    ("Tim", "Berners-Lee"),
)


WORDS_PER_CHARACTER = 0.55  # measured on sections translated from English


def count_words(text: str) -> int:
    """Count whitespace-separated words; Chinese has no spaces, so its characters count as the words they stand for."""
    characters = len(re.findall(f"[{HAN}]", text))
    others = re.sub(rf"[{HAN}\u3000-\u303f\uff00-\uffef]", " ", text).split()
    return len(others) + round(characters * WORDS_PER_CHARACTER)


def count_total_words(paper: Paper) -> int:
    """Count words across the abstract and body sections. The outline is not counted."""
    return count_words(paper.abstract) + sum(count_words(getattr(paper, name)) for name in BODY_SECTIONS)


def _same_person(name: str, given: str, surname: str) -> bool:
    found_surname, found_given = split_name(name)
    if found_surname.casefold() != surname.casefold():
        return False
    if not found_given:
        # A bare surname only counts when it is distinctive; "Li" or "Ng" alone could be anyone.
        return len(surname) > MIN_BARE_SURNAME
    # Initials such as "G." still match "Geoffrey"; a different first name does not.
    return found_given.replace(".", "")[:1].casefold() == given[0].casefold()


def _check_citations(paper: Paper, errors: list[str]) -> None:
    text = "\n".join(getattr(paper, name) for name in BODY_SECTIONS)
    count = len(paper.references)
    for number in sorted({int(number) for number in re.findall(r"\[(\d{1,2})\]", text)}):
        if not 0 < number <= count:
            errors.append(f"Citation has no matching reference: [{number}]")
    cited = {number for citation in CITATION.findall(text) for number in cited_numbers(citation)}
    for number, reference in enumerate(paper.references, start=1):
        if number not in cited:
            errors.append(f"Reference is not cited in the text: [{number}] {reference.title}")


def check_paper(paper: Paper) -> list[str]:
    """Return the list of errors; an empty list means the paper may be exported."""
    errors: list[str] = []

    for name in PRINTED_SECTIONS:
        if not getattr(paper, name).strip():
            errors.append(f"Missing required section: {name.replace('_', ' ')}")

    abstract_words = count_words(paper.abstract)
    min_abstract, max_abstract = ABSTRACT_WORDS
    if paper.abstract.strip() and not min_abstract <= abstract_words <= max_abstract:
        errors.append(f"Abstract has {abstract_words} words; it must be between {min_abstract} and {max_abstract}")

    keywords = [keyword.strip() for keyword in paper.keywords if keyword.strip()]
    min_keywords, max_keywords = KEYWORD_COUNT
    if not min_keywords <= len(keywords) <= max_keywords:
        errors.append(f"Keyword count is {len(keywords)}; it must be between {min_keywords} and {max_keywords}")

    total_words = count_total_words(paper)
    min_total, max_total = TOTAL_WORDS
    if not min_total <= total_words <= max_total:
        errors.append(f"Total length is {total_words} words; it must be between {min_total} and {max_total}")

    titles = [("Title", paper.title)]
    titles += [(f"Figure {number} caption", figure.caption) for number, figure in enumerate(paper.figures, start=1)]
    titles += [(f"Table {number} caption", table.caption) for number, table in enumerate(paper.tables, start=1)]
    for label, text in titles:
        if text.strip() and text != title_case(text):
            errors.append(f"{label} must be in title case: {title_case(text)}")

    if not paper.figures:
        errors.append("At least 1 figure is required")
    elif any(not figure.caption.strip() for figure in paper.figures):
        errors.append("Every figure must have a caption")

    if not paper.tables:
        errors.append("At least 1 table is required")
    elif any(not table.caption.strip() for table in paper.tables):
        errors.append("Every table must have a caption")

    if len(paper.references) < MIN_REFERENCES:
        errors.append(f"Reference count is {len(paper.references)}; at least {MIN_REFERENCES} are required")

    _check_citations(paper, errors)

    names = [author.name for author in paper.authors] + [name for item in paper.references for name in item.authors]
    text_parts = [getattr(paper, name) for name in PRINTED_SECTIONS]
    text_parts.extend(figure.caption for figure in paper.figures)
    text_parts.extend(table.caption for table in paper.tables)
    text = " ".join(text_parts).casefold()
    for given, surname in REAL_RESEARCHERS:
        full_name = f"{given} {surname}"
        if any(_same_person(name, given, surname) for name in names) or full_name.casefold() in text:
            errors.append(f"Real researcher is named: {full_name}")

    return errors
