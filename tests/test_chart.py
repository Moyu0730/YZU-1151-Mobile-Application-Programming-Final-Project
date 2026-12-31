from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from core.paper import Table, title_case
from tools import chart
from tools.chart import (
    FLOW_WIDTH,
    GRAY,
    SIZE,
    draw_allocation,
    draw_chart,
    draw_cumulative,
    draw_distribution,
    draw_flowchart,
    tick_step,
)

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


def test_chinese_text_is_wrapped_and_has_a_font_of_its_own(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(chart, "ROOT", tmp_path)
    draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    font = chart.load_font(chart.FONT_SIZE, text="\u8c93")
    lines = chart.wrap("\u8c93" * 40 + " naps  twice", draw, font).split("\n")
    assert len(lines) > 1
    assert "".join(lines).replace(" ", "") == "\u8c93" * 40 + "napstwice"
    assert all(draw.textlength(line, font=font) <= chart.BOX_WIDTH - 2 * chart.PADDING for line in lines)
    assert chart.wrap("Give each  cat a nap", draw, font) == "Give each cat a nap"
    assert draw_flowchart(["\u8c93" * 40, "Score it"]).path.endswith(".png")


def test_draws_the_scores_and_the_allocation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(chart, "ROOT", tmp_path)
    values = {"Control": [-3.0, 12.5, 40.0, 41.5, 60.0], "Treatment": [35.0, 52.0, 55.5, 70.0, 101.0]}
    figures = [draw_distribution(values), draw_cumulative(values), draw_allocation(TABLE, "Nap Score")]

    assert [(figure.caption, figure.section) for figure in figures] == [
        ("Distribution of the Control and Treatment Scores", "results"),
        ("Cumulative Proportion of the Control and Treatment Scores", "results"),
        ("Allocation of the Sample to the Groups", "method"),
    ]
    # The writers explain a figure from these facts, so they must match what is drawn.
    assert "Control: median 40.00, quartiles 4.75 and 50.75, range -3.00 to 60.00" in figures[0].description
    assert (
        "At 46.75, the median of all scores, 80% of the Control group and 20% of the Treatment"
        in figures[1].description
    )
    assert all(figure.description for figure in figures)
    for figure in figures:
        assert figure.caption == title_case(figure.caption)  # the checker requires it
        with Image.open(tmp_path / figure.path) as image:
            assert image.width == SIZE[0]
            assert len(image.getcolors(SIZE[0] * SIZE[1]) or []) > 1


def test_draw_flowchart(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(chart, "ROOT", tmp_path)
    short = draw_flowchart(["Recruit cats", "Measure naps"])
    long = draw_flowchart(["Recruit cats " * 12, "Measure naps"])

    assert short.caption == "Flowchart of the Study Procedure"
    assert short.section == "method"
    assert short.path.startswith("output/flowchart_")
    with Image.open(tmp_path / short.path) as first, Image.open(tmp_path / long.path) as second:
        assert first.width == second.width == FLOW_WIDTH
        assert second.height > first.height  # a long step wraps instead of running out of its box


@pytest.mark.parametrize(("top", "step"), [(62.5, 20), (100, 20), (100.1, 25), (7, 2), (0.9, 0.2)])
def test_tick_step(top: float, step: float) -> None:
    assert tick_step(top) == pytest.approx(step)
