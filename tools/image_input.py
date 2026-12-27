"""Let the model look at a figure the user uploaded."""

import io
from pathlib import Path

from agent_framework import Content, tool
from PIL import ExifTags, Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_SIDE = 2048  # pixels; the model refuses very large images
MAX_PRINT_SIDE = 4096  # pixels; over 1200 dpi in a column of the paper
MAX_PIXELS = 1_100_000_000  # opening one takes 4 GB of memory
Image.MAX_IMAGE_PIXELS = None  # fit_upload checks MAX_PIXELS itself
MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def fit_upload(data: bytes, name: str) -> bytes:
    """Return an uploaded image, scaled down to MAX_PRINT_SIDE when it is larger, in the same format.

    Raise ValueError, with the problem and the way out on lines of their own, when it cannot be used.
    """
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            too_large = (
                f"{name} is too large\nIt has {width} x {height} pixels, more than this program can open."
                f"\nSave it with at most {MAX_PRINT_SIDE} pixels on the long side, then add it again."
            )
            if width * height > MAX_PIXELS:
                raise ValueError(too_large)
            image.load()  # finds a file that ends too early
            if max(image.size) <= MAX_PRINT_SIDE:
                return data
            # Strip by strip: scaling a transparent image makes a copy of it, which would double the memory.
            step = max(image.size) // MAX_PRINT_SIDE
            kind = image.format
            mode = "RGB" if kind == "JPEG" else "RGBA"
            small = Image.new(mode, (-(-width // step), -(-height // step)))
            for top in range(0, height, step * 100):
                strip = image.crop((0, top, width, min(top + step * 100, height)))
                small.paste(strip.convert(mode).reduce(step), (0, top // step))
            turned = image.getexif().get(ExifTags.Base.Orientation, 1)
    except MemoryError as error:
        raise ValueError(too_large) from error
    except (OSError, SyntaxError) as error:
        raise ValueError(
            f"{name} cannot be opened\nThe file is damaged, or it is not a real image."
            "\nRemove it, or export it again from the program it came from."
        ) from error
    small.thumbnail((MAX_PRINT_SIDE, MAX_PRINT_SIDE))
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = turned  # a phone photo stays upright
    out = io.BytesIO()
    small.save(out, kind, **({"exif": exif} if turned != 1 else {}))
    return out.getvalue()


def load_image(path: str) -> tuple[bytes, str]:
    """Read an image under `output/` and return (bytes, media type); raise ValueError for anything else.

    A larger image than the model needs is scaled down to MAX_IMAGE_SIDE, and a transparent one gets the white
    of the paper: the model would see it on black.
    """
    file = (ROOT / path).resolve()
    if not file.is_relative_to(OUTPUT.resolve()):
        raise ValueError("The image must be inside the output folder")
    media_type = MEDIA_TYPES.get(file.suffix.lower())
    if media_type is None:
        raise ValueError("The image must be a PNG, JPEG, GIF or WebP file")
    if not file.is_file():
        raise ValueError(f"Image not found: {path}")
    if file.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError("The image must be at most 10 MB")
    try:
        with Image.open(file) as image:
            transparent = image.has_transparency_data
            if max(image.size) <= MAX_IMAGE_SIDE and not transparent:
                return file.read_bytes(), media_type
            jpeg = image.format == "JPEG"
            small = ImageOps.exif_transpose(image).convert("RGB" if jpeg else "RGBA")
    except OSError as error:
        raise ValueError(
            f"{file.name} cannot be opened\nThe file is damaged, or it is not a real image."
            "\nRemove it and generate the paper again."
        ) from error
    if transparent:
        small = Image.alpha_composite(Image.new("RGBA", small.size, "white"), small).convert("RGB")
    small.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    data = io.BytesIO()
    small.save(data, "JPEG" if jpeg else "PNG")
    return data.getvalue(), "image/jpeg" if jpeg else "image/png"


@tool(
    name="read_image",
    description="Look at the figure the user uploaded. The path is relative to the repo root, like output/id/a.png",
    result_parser=lambda result: result,
)
def read_image(path: str) -> list[Content]:
    """Return the image so the model can see it and write its caption."""
    data, media_type = load_image(path)
    return [Content.from_data(data, media_type)]
