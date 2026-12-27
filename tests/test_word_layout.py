import pytest

from tools.word_layout import lines_to_move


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
