from mcp_servers.fake_journal_server import list_fake_journals


def test_list_fake_journals() -> None:
    entries = list_fake_journals()
    assert entries
    for entry in entries:
        assert entry["journal"].startswith("Fictional ")
        assert entry["author"] in {"Fictional Wafflequark-01", "Fictional Teacupnova-02", "Fictional Cloudpretzel-03"}
