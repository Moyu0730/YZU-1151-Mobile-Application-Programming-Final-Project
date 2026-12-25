"""APA 7th edition reference formatting. A journal and a volume are wrapped in `*` to mark italics."""

from agent_framework import tool

from core.paper import Reference

MAX_LISTED_AUTHORS = 20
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
    for token in given.replace(".", ". ").split():
        parts.append("-".join(f"{piece[0].upper()}." for piece in token.rstrip(".").split("-") if piece))
    return " ".join(parts)


def _format_author(name: str) -> str:
    surname, given = split_name(name)
    initials = _initials(given)
    text = f"{surname}, {initials}" if initials else surname
    return text if text.endswith(".") else f"{text}."


def _format_authors(names: list[str]) -> str:
    authors = [_format_author(name) for name in names]
    if len(authors) == 1:
        return authors[0]
    if len(authors) > MAX_LISTED_AUTHORS:
        return f"{', '.join(authors[: MAX_LISTED_AUTHORS - 1])}, . . . {authors[-1]}"
    return f"{', '.join(authors[:-1])}, & {authors[-1]}"


def format_reference(reference: Reference) -> str:
    """Format one reference in APA 7 style; the journal and the volume are marked as `*italic*`."""
    title = reference.title.strip()
    if not title.endswith((".", "?", "!")):
        title += "."
    pages = reference.pages.replace("-", "\u2013")
    return (
        f"{_format_authors(reference.authors)} ({reference.year}). {title} "
        f"*{reference.journal}*, *{reference.volume}*({reference.issue}), {pages}."
    )


def sort_references(references: list[Reference]) -> list[Reference]:
    """Sort by the first author's surname, then by year, as APA 7 requires."""
    return sorted(references, key=lambda item: (split_name(item.authors[0])[0].casefold(), item.year))


@tool(name="format_apa_citation", description="Format one fictional journal article reference in APA 7th edition.")
def format_apa_citation(
    authors: list[str], year: int, title: str, journal: str, volume: int, issue: int, pages: str
) -> str:
    """Return the APA 7 reference text; use only fictional authors and fictional journals."""
    return format_reference(Reference(authors, year, title, journal, volume, issue, pages))
