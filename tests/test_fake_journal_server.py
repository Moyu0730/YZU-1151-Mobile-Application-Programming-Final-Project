import re

from mcp_servers.fake_journal_server import list_fake_journals


def test_list_fake_journals() -> None:
    entries = list_fake_journals()
    assert len({entry["journal"] for entry in entries}) >= 5
    assert any(len(entry["authors"]) > 1 for entry in entries)
    for entry in entries:
        assert all(word == "of" or word.istitle() for word in entry["journal"].split())
        assert isinstance(entry["authors"], list)
        assert entry["authors"]
        for author in entry["authors"]:
            assert re.fullmatch(r"[A-Z][a-z]+, [A-Z]\.", author)
            assert author.split(",")[0] in {
                "Wafflequark",
                "Crumborbit",
                "Teacupnova",
                "Cloudpretzel",
                "Drizzlewhisk",
                "Mistbutton",
                "Pillowcomet",
                "Quiltnova",
            }
