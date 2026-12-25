from pathlib import Path

import pytest
from PIL import Image

from core.paper import Table
from tools import chart
from tools.chart import GRAY, SIZE, draw_chart, tick_step

TABLE = Table(
    "Scores", ["Group", "n", "Mean", "SD"], [["Control", "30", "46.16", "9.96"], ["Treatment", "30", "54.45", "8.05"]]
)


def test_draw_chart(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(chart, "ROOT", tmp_path)
    first, second = draw_chart(TABLE), draw_chart(TABLE)

    assert first.caption == "Mean Scores of the Control and Treatment Groups"
    assert first.path.startswith("output/chart_")
    assert first.path.endswith(".png")
    assert first.path != second.path
    with Image.open(tmp_path / first.path) as image:
        assert image.size == SIZE
        colors = image.getcolors(SIZE[0] * SIZE[1])
        assert colors is not None
        assert GRAY in {color for _, color in colors}


@pytest.mark.parametrize(("top", "step"), [(62.5, 20), (100, 20), (7, 2), (0.9, 0.2)])
def test_tick_step(top: float, step: float) -> None:
    assert tick_step(top) == pytest.approx(step)
