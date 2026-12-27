import io
from pathlib import Path

import pytest
from PIL import ExifTags, Image

from tools import image_input
from tools.image_input import fit_upload, load_image, read_image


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


def encode(image: Image.Image, kind: str, **options: object) -> bytes:
    data = io.BytesIO()
    image.save(data, kind, **options)
    return data.getvalue()


@pytest.mark.parametrize(("kind", "mode"), [("PNG", "RGBA"), ("PNG", "P"), ("JPEG", "L"), ("WEBP", "RGB")])
def test_fits_a_very_large_upload(kind: str, mode: str) -> None:
    image = Image.new("RGB", (9001, 3003))
    image.paste("white", (0, 0, 4500, 3003))
    small = Image.open(io.BytesIO(fit_upload(encode(image.convert(mode), kind), "a")))
    assert (small.format, small.size) == (kind, (4096, 1367))
    left, right = (small.convert("L").getpixel((x, 700)) for x in (1000, 3000))
    assert left != right, "the picture is still there"


def test_a_phone_photo_stays_upright() -> None:
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    small = Image.open(io.BytesIO(fit_upload(encode(Image.new("RGB", (8000, 6000)), "JPEG", exif=exif), "a")))
    assert small.getexif()[ExifTags.Base.Orientation] == 6


def test_a_normal_upload_is_kept_and_a_bad_one_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    data = encode(Image.effect_noise((200, 200), 50), "PNG")
    assert fit_upload(data, "a.png") == data
    for bad in (b"not an image", data[: len(data) // 2]):
        with pytest.raises(ValueError, match=r"^my cat\.png cannot be opened\n"):
            fit_upload(bad, "my cat.png")
    monkeypatch.setattr(image_input, "MAX_PIXELS", 100)
    with pytest.raises(ValueError, match=r"^a\.png is too large\nIt has 200 x 200 pixels"):
        fit_upload(data, "a.png")


def test_shows_a_transparent_image_on_white(output: Path) -> None:
    Image.new("RGBA", (8, 8), (0, 0, 0, 0)).save(output / "clear.png")
    data, _ = load_image("output/clear.png")
    assert Image.open(io.BytesIO(data)).getpixel((0, 0)) == (255, 255, 255)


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
