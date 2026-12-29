import pytest

from core.equation import display, parse, tidy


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
