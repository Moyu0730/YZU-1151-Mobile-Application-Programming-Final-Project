import pytest

from core.equation import display, parse, tidy, too_wide


def test_parses_fractions_roots_and_indices() -> None:
    assert parse("S=100(f+d)/2") == [
        "row",
        ["name", "S"],
        ["op", "="],
        ["num", "100"],
        ["frac", ["row", ["name", "f"], ["op", "+"], ["name", "d"]], ["num", "2"]],
    ]
    assert parse("sqrt(SD_T^2/n)") == [
        "sqrt",
        ["frac", ["script", ["name", "SD"], ["name", "T"], ["num", "2"]], ["name", "n"]],
    ]
    assert parse("a*(b-1)") == [
        "row",
        ["name", "a"],
        ["op", "\u00d7"],
        ["paren", ["row", ["name", "b"], ["op", "\u2212"], ["num", "1"]]],
    ]


@pytest.mark.parametrize("text", ["", "a+", "(a", "a)", "a//b", "/b", "x_1_2", "x^", "a&b"])
def test_rejects_a_broken_equation(text: str) -> None:
    with pytest.raises(ValueError, match=r"equation|bracket|fraction|indices"):
        parse(text)
    assert display(f"$${text}$$") is None


def test_display_needs_a_line_of_its_own() -> None:
    assert display(" $$a=b$$ ") == "a=b"
    assert display("where $$a=b$$ holds") is None


def test_tidy() -> None:
    text = r"We use $$S = \frac{f}{F} \times 100$$, where $ S $ is it."
    assert tidy(text) == "We use\n$$S=(f)/(F)\u00d7100$$\nwhere $S$ is it."
    assert tidy(r"\[a = b.\]" + "\n\nThen \\(n_T = 30\\).") == "$$a=b$$\n\nThen $n_T=30$."
    assert tidy("$$S=100*[(a-4)/24]$$") == "$$S=100\u00d7((a-4)/24)$$"
    assert tidy("(M = 5.21), t(55) = 4.1, p < .001") == "(M=5.21), t(55)=4.1, p<.001"
    assert tidy("t(55)=4.1,p<.001, d=1.1") == "t(55)=4.1, p<.001, d=1.1"
    assert tidy("It costs $5 and $6 more.") == "It costs $5 and $6 more."


def test_too_wide() -> None:
    fits = "$$S=100\u00d7(0\u00d7n_r/N+1\u00d7n_o/(3\u00d7N)+2\u00d7n_g/(3\u00d7N)+n_b/N)$$"  # fills a column
    test = "$$t=(M_T-M_C)/sqrt(SD_T^2/n_T+SD_C^2/n_C)$$"
    assert too_wide(f"The score is\n{fits}\nand\n{test}\nwhere $S$ is it.") is None
    ratings = "S=100\u00d7(" + "+".join(f"r_{number}" for number in range(1, 21)) + ")/20"
    assert too_wide(f"The score is\n{test}\nand\n$${ratings}$$") == ratings
