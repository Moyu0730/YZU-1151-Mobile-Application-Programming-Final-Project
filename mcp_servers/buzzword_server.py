from fastmcp import FastMCP

mcp = FastMCP(name="buzzword_server")


@mcp.tool
def get_buzzwords() -> list[str]:
    """Return playful academic terms in Traditional Chinese for fictional papers."""
    return [
        "\u8de8\u7dad\u5ea6\u8026\u5408",
        "\u975e\u7dda\u6027\u62d6\u5ef6\u6548\u61c9",
        "\u91cf\u5b50\u7761\u610f\u6ce2\u52d5",
    ]


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8000, path="/mcp")
