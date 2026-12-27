"""Export gate: enforce README Paper Format content rules and block real researchers."""

import re

from core.paper import (
    ABSTRACT_WORDS,
    BODY_SECTIONS,
    KEYWORD_COUNT,
    MIN_REFERENCES,
    TOTAL_WORDS,
    Paper,
    Reference,
    title_case,
)
from tools.citation import split_name

MIN_BARE_SURNAME = 4
PRINTED_SECTIONS = ("title", "abstract", *BODY_SECTIONS)
CITATION_SECTIONS = ("abstract", *BODY_SECTIONS)

_SURNAME = r"(?:(?:van|von|de|del|der|la|le|da|di|De|Van|Von|La|Le)\s+)*[A-Z\u00C0-\u024F][A-Za-z\u00C0-\u024F'\-]*"
_CITATION_PREFIX = re.compile(r"^(?:e\.g\.,|i\.e\.,|cf\.|see(?:\s+also)?)\s+", re.IGNORECASE)
_PAGE_LOCATOR = re.compile(r",\s*pp?\.\s*[\d\-\u2013]+$")
_ET_AL_CITATION = re.compile(rf"^(?P<first>{_SURNAME})\s+et\s+al\.,\s*(?P<years>\d{{4}}(?:,\s*\d{{4}})*)$")
_TWO_AUTHOR_CITATION = re.compile(
    rf"^(?P<first>{_SURNAME})\s*&\s*(?P<second>{_SURNAME}),\s*(?P<years>\d{{4}}(?:,\s*\d{{4}})*)$"
)
_SINGLE_AUTHOR_CITATION = re.compile(rf"^(?P<first>{_SURNAME}),\s*(?P<years>\d{{4}}(?:,\s*\d{{4}})*)$")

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


def count_words(text: str) -> int:
    """Count whitespace-separated words in text."""
    return len(text.split())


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


def _parse_citations(text: str) -> list[tuple[tuple[str, ...], bool, int, str]]:
    """Extract parenthetical APA 7 citations as (folded_surnames, is_et_al, year, display)."""
    citations: list[tuple[tuple[str, ...], bool, int, str]] = []
    for group in re.findall(r"\(([^()]+)\)", text):
        for raw_segment in group.split(";"):
            segment = _PAGE_LOCATOR.sub("", _CITATION_PREFIX.sub("", raw_segment.strip())).strip()
            if not segment:
                continue
            if match := _ET_AL_CITATION.match(segment):
                first = match.group("first")
                for year_text in match.group("years").split(","):
                    year = int(year_text.strip())
                    citations.append(((first.casefold(),), True, year, f"({first} et al., {year})"))
            elif match := _TWO_AUTHOR_CITATION.match(segment):
                first, second = match.group("first"), match.group("second")
                for year_text in match.group("years").split(","):
                    year = int(year_text.strip())
                    citations.append(
                        ((first.casefold(), second.casefold()), False, year, f"({first} & {second}, {year})")
                    )
            elif match := _SINGLE_AUTHOR_CITATION.match(segment):
                first = match.group("first")
                for year_text in match.group("years").split(","):
                    year = int(year_text.strip())
                    citations.append(((first.casefold(),), False, year, f"({first}, {year})"))
    return citations


def _reference_surnames(reference: Reference) -> tuple[str, ...]:
    return tuple(split_name(author)[0] for author in reference.authors if author.strip())


def _citation_matches_reference(
    citation_surnames: tuple[str, ...], is_et_al: bool, year: int, reference: Reference
) -> bool:
    if reference.year != year:
        return False
    surnames = tuple(surname.casefold() for surname in _reference_surnames(reference))
    if not surnames:
        return False
    if is_et_al:
        return len(surnames) >= 3 and surnames[0] == citation_surnames[0]
    return surnames == citation_surnames


def _has_narrative_citation(text: str, reference: Reference) -> bool:
    surnames = _reference_surnames(reference)
    if not surnames:
        return False
    year = re.escape(str(reference.year))
    if len(surnames) == 1:
        pattern = rf"\b{re.escape(surnames[0])}\s*\({year}\)"
    elif len(surnames) == 2:
        pattern = rf"\b{re.escape(surnames[0])}\s+(?:and|&)\s+{re.escape(surnames[1])}\s*\({year}\)"
    else:
        pattern = rf"\b{re.escape(surnames[0])}\s+et\s+al\.\s*\({year}\)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _format_reference_label(reference: Reference) -> str:
    surnames = _reference_surnames(reference)
    if not surnames:
        return f"Unknown ({reference.year})"
    if len(surnames) == 1:
        return f"{surnames[0]} ({reference.year})"
    if len(surnames) == 2:
        return f"{surnames[0]} & {surnames[1]} ({reference.year})"
    return f"{surnames[0]} et al. ({reference.year})"


def _check_citations(paper: Paper, errors: list[str]) -> None:
    citation_text = "\n".join(getattr(paper, name) for name in CITATION_SECTIONS)
    citations = _parse_citations(citation_text)

    seen_missing: set[str] = set()
    for surnames, is_et_al, year, display in citations:
        if display in seen_missing:
            continue
        if not any(_citation_matches_reference(surnames, is_et_al, year, item) for item in paper.references):
            seen_missing.add(display)
            errors.append(f"Citation has no matching reference: {display}")

    for reference in paper.references:
        matched_parenthetical = any(
            _citation_matches_reference(surnames, is_et_al, year, reference)
            for surnames, is_et_al, year, _ in citations
        )
        if not matched_parenthetical and not _has_narrative_citation(citation_text, reference):
            errors.append(f"Reference is not cited in the text: {_format_reference_label(reference)}")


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
