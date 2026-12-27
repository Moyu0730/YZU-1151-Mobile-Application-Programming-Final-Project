"""Let the model look at a figure the user uploaded."""

import io
from pathlib import Path

from agent_framework import Content, tool
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_SIDE = 2048  # pixels; the model refuses very large images. The paper still prints the original
MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def load_image(path: str) -> tuple[bytes, str]:
    """Read an image under `output/` and return (bytes, media type); raise ValueError for anything else.

    A larger image than the model needs is scaled down to MAX_IMAGE_SIDE.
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
            if max(image.size) <= MAX_IMAGE_SIDE:
                return file.read_bytes(), media_type
            jpeg = image.format == "JPEG"
            small = ImageOps.exif_transpose(image).convert("RGB" if jpeg else "RGBA")
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError(
            f"The uploaded image {file.name} cannot be opened: its file is damaged or not a real image. "
            "Remove it and generate the paper again."
        ) from error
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
