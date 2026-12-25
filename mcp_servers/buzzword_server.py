from fastmcp import FastMCP

mcp = FastMCP(name="buzzword_server")


@mcp.tool
def get_buzzwords() -> list[str]:
    """Return English academic terms for fictional papers."""
    return [
        "cross-dimensional coupling",
        "nonlinear procrastination effect",
        "quantum fluctuations in drowsiness",
    ]


if __name__ == "__main__":
    mcp.run(transport="http", host="127.0.0.1", port=8000, path="/mcp")
