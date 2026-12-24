import re
from pathlib import Path

from fastmcp import FastMCP

OUTPUT = Path(__file__).resolve().parents[1] / "output"
mcp = FastMCP(name="filesystem_server")


def output_directory() -> Path:
    if OUTPUT.resolve() != OUTPUT:
        raise ValueError("Redirected output directory")
    OUTPUT.mkdir(exist_ok=True)
    return OUTPUT


def text_path(filename: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.(txt|md|json|csv)", filename) or re.match(
        r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])\.", filename
    ):
        raise ValueError("Expected a simple text filename")
    path = output_directory() / filename
    if path.is_symlink() or path.resolve() != path or (path.exists() and path.stat().st_nlink != 1):
        raise ValueError("Links are not allowed")
    return path


@mcp.tool
def list_output_files() -> list[str]:
    """List regular files in output."""
    return sorted(item.name for item in output_directory().iterdir() if not item.is_symlink() and item.is_file())


@mcp.tool
def read_output_file(filename: str) -> str:
    """Read a UTF-8 txt, md, json or csv file in output."""
    return text_path(filename).read_text(encoding="utf-8")


@mcp.tool
def create_output_file(filename: str, content: str) -> None:
    """Create a new UTF-8 txt, md, json or csv file in output without overwriting."""
    with text_path(filename).open("x", encoding="utf-8") as stream:
        stream.write(content)


if __name__ == "__main__":
    mcp.run(transport="stdio")
