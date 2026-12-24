from fastmcp import FastMCP
from typing_extensions import TypedDict

mcp = FastMCP(name="fake_journal_server")


class FakeJournal(TypedDict):
    journal: str
    authors: list[str]


@mcp.tool
def list_fake_journals() -> list[FakeJournal]:
    """Return fictional journals and their invented authors in APA 7 reference format."""
    return [
        {"journal": "Journal of Lunar Toast", "authors": ["Wafflequark, Q.", "Crumborbit, L."]},
        {"journal": "Review of Elastic Tuesdays", "authors": ["Teacupnova, T."]},
        {"journal": "Annals of Reverse Rain", "authors": ["Cloudpretzel, C.", "Drizzlewhisk, D."]},
        {"journal": "Quarterly Review of Invisible Umbrellas", "authors": ["Mistbutton, U."]},
        {"journal": "Journal of Interplanetary Naps", "authors": ["Pillowcomet, P.", "Quiltnova, S."]},
    ]


if __name__ == "__main__":
    mcp.run(transport="stdio")
