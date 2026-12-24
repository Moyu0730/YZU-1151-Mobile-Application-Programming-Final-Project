from fastmcp import FastMCP

mcp = FastMCP(name="fake_journal_server")


@mcp.tool
def list_fake_journals() -> list[dict[str, str]]:
    """Return only invented journal and author pairs. Preserve fictional identifiers verbatim."""
    return [
        {"journal": "Fictional Journal of Lunar Toast", "author": "Fictional Wafflequark-01"},
        {"journal": "Fictional Review of Elastic Tuesdays", "author": "Fictional Teacupnova-02"},
        {"journal": "Fictional Annals of Reverse Rain", "author": "Fictional Cloudpretzel-03"},
    ]


if __name__ == "__main__":
    mcp.run(transport="stdio")
