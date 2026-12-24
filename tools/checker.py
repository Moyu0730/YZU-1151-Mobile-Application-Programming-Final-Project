"""Export gate: the paper must have a printable length of 2000-4000 characters and no real researcher."""

from core.paper import Paper
from tools.citation import split_name

MIN_LENGTH = 2000
MAX_LENGTH = 4000
MIN_BARE_SURNAME = 4
PRINTED_SECTIONS = ("title", "abstract", "related_work", "method", "results", "conclusion")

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


def count_length(paper: Paper) -> int:
    """Count the printed characters, without whitespace. The outline is not printed."""
    return sum(len("".join(getattr(paper, name).split())) for name in PRINTED_SECTIONS)


def _same_person(name: str, given: str, surname: str) -> bool:
    found_surname, found_given = split_name(name)
    if found_surname.casefold() != surname.casefold():
        return False
    if not found_given:
        # A bare surname only counts when it is distinctive; "Li" or "Ng" alone could be anyone.
        return len(surname) > MIN_BARE_SURNAME
    # Initials such as "G." still match "Geoffrey"; a different first name does not.
    return found_given.replace(".", "")[:1].casefold() == given[0].casefold()


def check_paper(paper: Paper) -> list[str]:
    """Return the list of errors; an empty list means the paper may be exported."""
    errors: list[str] = []
    length = count_length(paper)
    if not MIN_LENGTH <= length <= MAX_LENGTH:
        errors.append(f"Length is {length} characters; it must be between {MIN_LENGTH} and {MAX_LENGTH}")

    names = [author.name for author in paper.authors] + [name for item in paper.references for name in item.authors]
    text = " ".join(getattr(paper, name) for name in PRINTED_SECTIONS).casefold()
    for given, surname in REAL_RESEARCHERS:
        full_name = f"{given} {surname}"
        if any(_same_person(name, given, surname) for name in names) or full_name.casefold() in text:
            errors.append(f"Real researcher is named: {full_name}")
    return errors
