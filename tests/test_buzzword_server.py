from mcp_servers.buzzword_server import get_buzzwords


def test_get_buzzwords() -> None:
    terms = get_buzzwords()
    assert len(set(terms)) >= 3
    assert all(any("\u4e00" <= char <= "\u9fff" for char in term) for term in terms)
