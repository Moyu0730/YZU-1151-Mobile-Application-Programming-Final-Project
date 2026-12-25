from pathlib import Path

import pytest

from tools import image_input
from tools.image_input import load_image, read_image


@pytest.fixture
def output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(image_input, "ROOT", tmp_path)
    monkeypatch.setattr(image_input, "OUTPUT", tmp_path / "output")
    (tmp_path / "output").mkdir()
    return tmp_path / "output"


def test_loads_an_image_in_output(output: Path) -> None:
    (output / "figure.png").write_bytes(b"png-bytes")
    assert load_image("output/figure.png") == (b"png-bytes", "image/png")


def test_rejects_a_path_outside_output(output: Path) -> None:
    (output.parent / "secret.png").write_bytes(b"x")
    with pytest.raises(ValueError, match="output folder"):
        load_image("output/../secret.png")


def test_rejects_other_file_types_and_missing_files(output: Path) -> None:
    (output / "notes.txt").write_text("hi")
    with pytest.raises(ValueError, match="PNG, JPEG, GIF or WebP"):
        load_image("output/notes.txt")
    with pytest.raises(ValueError, match="not found"):
        load_image("output/missing.png")


def test_rejects_an_image_over_10_mb(output: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (output / "big.png").write_bytes(b"12345")
    monkeypatch.setattr(image_input, "MAX_IMAGE_BYTES", 4)
    with pytest.raises(ValueError, match="10 MB"):
        load_image("output/big.png")


def test_tool_returns_image_content(output: Path) -> None:
    (output / "figure.jpg").write_bytes(b"jpg-bytes")
    contents = read_image.func("output/figure.jpg")  # type: ignore[misc]
    assert len(contents) == 1
    assert contents[0].media_type == "image/jpeg"
