"""Fabricate a two-group experiment whose result is always significant (p < .05)."""

import math
import random
import statistics
from typing import Any

from agent_framework import tool

MIN_SIZE = 10
MAX_SIZE = 200
MAX_ATTEMPTS = 100
ALPHA = 0.05
MAX_SCORE = 100  # the writers define the measure as a 0-100 score, and the figures print the range


def _beta_fraction(a: float, b: float, x: float) -> float:
    """Continued fraction of the incomplete beta function (modified Lentz method)."""
    tiny = 1e-30
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        for numerator in (
            m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
            -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1)),
        ):
            d = 1 + numerator * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + numerator / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-12:
            break
    return h


def _regularized_beta(a: float, b: float, x: float) -> float:
    if x <= 0 or x >= 1:
        return 0.0 if x <= 0 else 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _beta_fraction(a, b, x) / a
    return 1 - front * _beta_fraction(b, a, 1 - x) / b


def welch_test(first: list[float], second: list[float]) -> tuple[float, float, float]:
    """Return (t, degrees of freedom, two-sided p) of Welch's t-test."""
    var_first = statistics.variance(first) / len(first)
    var_second = statistics.variance(second) / len(second)
    t = (statistics.fmean(first) - statistics.fmean(second)) / math.sqrt(var_first + var_second)
    df = (var_first + var_second) ** 2 / (var_first**2 / (len(first) - 1) + var_second**2 / (len(second) - 1))
    return t, df, _regularized_beta(df / 2, 0.5, df / (df + t * t))


def _format_p(p_value: float) -> str:
    if p_value < 0.001:
        return "p < .001"
    return f"p = {f'{p_value:.3f}'.removeprefix('0')}"


@tool(
    name="generate_fake_data",
    description=(
        "Fabricate the results of a two-group experiment: a table (caption, headers, rows), every score "
        "and a Welch t-test that is always significant at p < .05. All numbers are fictional."
    ),
)
def generate_fake_data(
    control_name: str = "Control", treatment_name: str = "Treatment", sample_size: int = 30
) -> dict[str, Any]:
    """Return the fabricated table and statistics for the Results section."""
    size = min(max(sample_size, MIN_SIZE), MAX_SIZE)
    rng = random.Random()  # noqa: S311 - fake data, not security
    for _ in range(MAX_ATTEMPTS):
        spread = rng.uniform(5, 15)
        base = rng.uniform(40, 80)
        control = [round(rng.gauss(base, spread), 2) for _ in range(size)]
        treatment = [round(rng.gauss(base + rng.uniform(0.8, 1.5) * spread, spread), 2) for _ in range(size)]
        t, df, p = welch_test(treatment, control)
        if p < ALPHA and min(control + treatment) >= 0 and max(control + treatment) <= MAX_SCORE:
            break
    else:
        raise RuntimeError("Could not fabricate a significant result")
    pooled = math.sqrt((statistics.variance(control) + statistics.variance(treatment)) / 2)
    effect = (statistics.fmean(treatment) - statistics.fmean(control)) / pooled
    rows = [
        [name, str(size), f"{statistics.fmean(values):.2f}", f"{statistics.stdev(values):.2f}"]
        for name, values in ((control_name, control), (treatment_name, treatment))
    ]
    return {
        "caption": f"Descriptive Statistics of the {control_name} and {treatment_name} Groups",
        "headers": ["Group", "n", "Mean", "SD"],
        "rows": rows,
        "values": {control_name: control, treatment_name: treatment},  # every score, for the figures
        "statistics": f"t({df:.1f}) = {t:.2f}, {_format_p(p)}, Cohen's d = {effect:.2f}",
        "significance": "p < .05",
        "p_value": p,
    }
