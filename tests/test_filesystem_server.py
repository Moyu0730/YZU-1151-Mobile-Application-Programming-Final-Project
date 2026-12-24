from pathlib import Path

import pytest

from mcp_servers import filesystem_server as server


def test_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "OUTPUT", tmp_path.resolve() / "output")
    server.create_output_file("draft.md", "text")
    assert server.list_output_files() == ["draft.md"]
    assert server.read_output_file("draft.md") == "text"
    with pytest.raises(FileExistsError):
        server.create_output_file("draft.md", "replacement")


@pytest.mark.parametrize("name", ["../outside.txt", r"..\outside.txt", "/outside.txt", "C:/outside.txt", "CON.txt"])
def test_invalid_name(name: str) -> None:
    with pytest.raises(ValueError, match="simple text filename"):
        server.read_output_file(name)


def test_links(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve() / "output"
    monkeypatch.setattr(server, "OUTPUT", root)
    root.mkdir()
    try:
        (root / "link.txt").symlink_to(tmp_path / "outside.txt")
    except OSError:
        pytest.skip("Symlink creation unavailable")
    with pytest.raises(ValueError, match="Links"):
        server.create_output_file("link.txt", "blocked")
