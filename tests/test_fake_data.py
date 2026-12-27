import statistics

import pytest

from tools.fake_data import _format_p, generate_fake_data, welch_test


def test_welch_p_value_matches_the_t_table() -> None:
    first = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    second = [x + 2.5 for x in first]
    t, df, p = welch_test(first, second)
    assert t == pytest.approx(-2.31, abs=0.01)
    assert df == pytest.approx(10.0)
    assert p == pytest.approx(0.043, abs=0.002)


def test_formats_p_value_without_leading_zero() -> None:
    assert _format_p(0.0004) == "p < .001"
    assert _format_p(0.032) == "p = .032"


def test_result_is_always_significant() -> None:
    for _ in range(30):
        data = generate_fake_data.func(sample_size=20)  # type: ignore[misc]
        assert data["p_value"] < 0.05
        assert data["significance"] == "p < .05"
        assert all(0 <= score <= 100 for scores in data["values"].values() for score in scores)
        assert "p = 0." not in data["statistics"]
        assert "p < 0." not in data["statistics"]
        assert "p < .001" in data["statistics"] or "p = ." in data["statistics"]


def test_table_has_a_row_per_group_with_the_given_sample_size() -> None:
    data = generate_fake_data.func("Water", "Tea", 40)  # type: ignore[misc]
    assert data["headers"] == ["Group", "n", "Mean", "SD"]
    assert [row[0] for row in data["rows"]] == ["Water", "Tea"]
    assert all(row[1] == "40" for row in data["rows"])
    assert data["caption"] == "Descriptive Statistics of the Water and Tea Groups"
    for name, _, mean, sd in data["rows"]:  # the figures drawn from the scores agree with the table
        scores = data["values"][name]
        assert (f"{statistics.fmean(scores):.2f}", f"{statistics.stdev(scores):.2f}") == (mean, sd)


def test_sample_size_is_clamped() -> None:
    data = generate_fake_data.func(sample_size=1)  # type: ignore[misc]
    assert data["rows"][0][1] == "10"
