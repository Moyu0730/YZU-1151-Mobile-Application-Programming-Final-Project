"""IEEE references and the numbered citations in the text. `*` marks italics."""

import re
from dataclasses import replace

from agent_framework import tool

from core.paper import BODY_SECTIONS, Paper, Reference

MAX_LISTED_AUTHORS = 6
_BRACKET = r"\[\d{1,2}(?:\s*[,\u2013-]\s*\d{1,2})*\]"
CITATION = re.compile(rf"{_BRACKET}(?:\s*[,;\u2013-]?\s*{_BRACKET})*")  # [1], [1], [3] or [1]-[3]; also [1, 3]
CJK_START = 0x2E80


def split_name(name: str) -> tuple[str, str]:
    """Return (surname, given names) for "Given Surname", "Surname, Given" or a name written without spaces."""
    name = name.strip()
    if "," in name:
        surname, given = name.split(",", 1)
        return surname.strip(), given.strip()
    if any(ord(char) >= CJK_START for char in name) or " " not in name:
        return name, ""
    given, surname = name.rsplit(" ", 1)
    return surname, given.strip()


def _initials(given: str) -> str:
    parts = []
    for token in re.sub(r"\.(?!-)", ". ", given).split():
        parts.append("-".join(f"{piece[0].upper()}." for piece in token.rstrip(".").split("-") if piece))
    return " ".join(parts)


def _format_author(name: str) -> str:
    surname, given = split_name(name)
    return f"{_initials(given)} {surname}".strip()


def _format_authors(names: list[str]) -> str:
    authors = [_format_author(name) for name in names]
    if len(authors) > MAX_LISTED_AUTHORS:
        return f"{authors[0]} *et al.*"
    if len(authors) < 3:
        return " and ".join(authors)
    return f"{', '.join(authors[:-1])}, and {authors[-1]}"


def format_reference(reference: Reference) -> str:
    """Format one reference in IEEE style, without its number; the journal is marked as `*italic*`."""
    title = reference.title.strip().removesuffix(".")
    if not title.endswith(("?", "!")):
        title += ","
    unit = "pp." if "-" in reference.pages or "\u2013" in reference.pages else "p."
    pages = reference.pages.replace("-", "\u2013")
    return (
        f"{_format_authors(reference.authors)}, \u201c{title}\u201d *{reference.journal}*, vol. {reference.volume}, "
        f"no. {reference.issue}, {unit} {pages}, {reference.year}."
    )


def cited_numbers(citation: str) -> list[int]:
    """The numbers of one match of CITATION, ranges included: [1]-[3] is 1, 2, 3."""
    numbers: list[int] = []
    until = False
    for token in re.findall(r"\d+|[\u2013-]", citation):
        if not token.isdigit():
            until = True
            continue
        numbers.extend(range(numbers[-1] + 1, int(token) + 1) if until else [int(token)])
        until = False
    return numbers


def _print_citation(numbers: list[int]) -> str:
    """[1], [2] for two in a row, [1]-[3] for more."""
    runs: list[list[int]] = []
    for number in sorted(set(numbers)):
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    parts = [
        f"[{run[0]}]\u2013[{run[-1]}]" if len(run) > 2 else ", ".join(f"[{number}]" for number in run) for run in runs
    ]
    return ", ".join(parts)


def number_citations(paper: Paper) -> Paper:
    """Number the references in the order the text first cites them, as IEEE asks; one never cited is left out."""
    order: list[int] = []

    def cites(citation: str) -> list[int]:  # [0, 10] is an interval, not a citation
        numbers = cited_numbers(citation)
        return numbers if all(0 < number <= len(paper.references) for number in numbers) else []

    for section in BODY_SECTIONS:
        for citation in CITATION.findall(getattr(paper, section)):
            order.extend(number for number in cites(citation) if number not in order)

    def renumber(match: re.Match[str]) -> str:
        numbers = cites(match[0])
        return _print_citation([order.index(number) + 1 for number in numbers]) if numbers else match[0]

    numbered = replace(paper, references=[paper.references[number - 1] for number in order])
    for section in BODY_SECTIONS:
        setattr(numbered, section, CITATION.sub(renumber, getattr(paper, section)))
    return numbered


@tool(name="format_ieee_citation", description="Format one fictional journal article reference in IEEE style.")
def format_ieee_citation(
    authors: list[str], year: int, title: str, journal: str, volume: int, issue: int, pages: str
) -> str:
    """Return the IEEE reference text; use only fictional authors and fictional journals."""
    return format_reference(Reference(authors, year, title, journal, volume, issue, pages))
