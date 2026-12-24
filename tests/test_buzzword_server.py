import re

from mcp_servers.buzzword_server import get_buzzwords


def test_get_buzzwords() -> None:
    terms = get_buzzwords()
    assert len(set(terms)) >= 3
    assert "cross-dimensional coupling" in terms
    assert "nonlinear procrastination effect" in terms
    assert all(re.fullmatch(r"[A-Za-z]+(?:[ -][A-Za-z]+)*", term) for term in terms)
