from types import SimpleNamespace

import pytest

from tools.word_layout import _Layout, line_height, lines_to_move


@pytest.mark.parametrize(
    ("room", "hyphenated", "total", "count"),
    [
        (9, set(), 5, 5),  # the whole paragraph fits
        (3, set(), 8, 3),
        (3, {3}, 8, 2),  # never cut inside a hyphenated word
        (2, {2}, 8, 0),
        (4, set(), 5, 3),  # two lines stay behind
        (3, set(), 4, 2),
        (2, set(), 3, 0),  # three lines cannot be cut
    ],
)
def test_lines_to_move(room: int, hyphenated: set[int], total: int, count: int) -> None:
    starts = [(line * 50, line in hyphenated) for line in range(total)]
    assert lines_to_move(room, starts, total) == count


@pytest.mark.parametrize(("text", "height"), [("Cats nap.", 11.5), ("Figure 2\u986f\u793a", 13)])
def test_line_height(text: str, height: float) -> None:
    last = SimpleNamespace(Font=SimpleNamespace(Size=10))
    paragraph = SimpleNamespace(Text=text, Characters=SimpleNamespace(Last=last))
    assert line_height(paragraph) == pytest.approx(height)


def test_text_has_one_character_per_position() -> None:
    # Word counts UTF-16 units and leaves the label of a link out of the text.
    link = '\x13LINK "a"\x14Figure 2\x15'
    content = f"Here \U0001d446 is it, see {link}. The end"
    units = content.encode("utf-16-le")
    first = units.index(link.encode("utf-16-le")) // 2
    field = SimpleNamespace(Code=SimpleNamespace(Start=first + 1), Result=SimpleNamespace(End=first + len(link) - 1))

    def text_range(start: int, end: int) -> SimpleNamespace:
        return SimpleNamespace(Text=units[start * 2 : end * 2].decode("utf-16-le"), Fields=[field])

    layout = _Layout.__new__(_Layout)
    layout.document = SimpleNamespace(Range=text_range)
    text = layout.text(0, len(units) // 2)
    assert text == f"Here xx is it, see {'x' * len(link)}. The end"
    assert len(text) == len(units) // 2
