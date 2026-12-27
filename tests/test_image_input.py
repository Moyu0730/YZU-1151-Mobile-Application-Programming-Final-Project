import io
from pathlib import Path

import pytest
from PIL import Image

from tools import image_input
from tools.image_input import load_image, read_image


@pytest.fixture
def output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(image_input, "ROOT", tmp_path)
    monkeypatch.setattr(image_input, "OUTPUT", tmp_path / "output")
    (tmp_path / "output").mkdir()
    return tmp_path / "output"


def test_loads_an_image_in_output(output: Path) -> None:
    Image.new("RGB", (8, 8)).save(output / "figure.png")
    assert load_image("output/figure.png") == ((output / "figure.png").read_bytes(), "image/png")


@pytest.mark.parametrize(
    ("name", "media_type"), [("a.png", "image/png"), ("a.jpg", "image/jpeg"), ("a.webp", "image/png")]
)
def test_scales_a_large_image_down(output: Path, name: str, media_type: str) -> None:
    Image.new("RGB", (6000, 3000), "red").save(output / name)
    original = (output / name).read_bytes()
    data, sent_as = load_image(f"output/{name}")
    assert sent_as == media_type
    assert Image.open(io.BytesIO(data)).size == (2048, 1024)
    assert (output / name).read_bytes() == original, "the paper prints the original"


def test_rejects_a_broken_image(output: Path) -> None:
    (output / "broken.png").write_bytes(b"not an image")
    with pytest.raises(ValueError, match=r"broken\.png cannot be opened"):
        load_image("output/broken.png")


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
    Image.new("RGB", (8, 8)).save(output / "figure.jpg")
    contents = read_image.func("output/figure.jpg")  # type: ignore[misc]
    assert len(contents) == 1
    assert contents[0].media_type == "image/jpeg"
