"""Draw the figures every paper has: the Method flowchart and the bar chart of the fake table's group means."""

import math
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.paper import Figure, Table

ROOT = Path(__file__).resolve().parent.parent
SIZE = (900, 640)  # printed one column wide, so the text stays readable
LEFT, RIGHT, TOP, BOTTOM = 160, 60, 50, 120  # plot margins in px
FONT_SIZE = 32
BLACK, GRAY, WHITE = (0, 0, 0), (170, 170, 170), (255, 255, 255)
TICKS = 5
FLOW_WIDTH, BOX_WIDTH, PADDING, GAP, LINE = 880, 760, 24, 80, 40  # flowchart layout in px


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("times.ttf", size)
    except OSError:
        return ImageFont.load_default(size)


def tick_step(top: float) -> float:
    """The smallest 1, 2, 2.5 or 5 times a power of ten that covers `top` in at most TICKS steps."""
    magnitude = 10.0 ** math.floor(math.log10(top / TICKS))
    return next(f * magnitude for f in (1, 2, 2.5, 5, 10) if f * magnitude * TICKS >= top)


def draw_chart(table: Table, out_dir: str = "output") -> Figure:
    """Draw the means with one-SD error bars and return the figure with its repo-relative path."""
    groups = [row[0] for row in table.rows]
    means = [float(row[2]) for row in table.rows]
    sds = [float(row[3]) for row in table.rows]
    top = max(m + s for m, s in zip(means, sds, strict=True))
    step = tick_step(top)
    y_max = step * math.ceil(top / step)

    image = Image.new("RGB", SIZE, WHITE)
    draw = ImageDraw.Draw(image)
    font = load_font(FONT_SIZE)
    x0, y0, x1, y1 = LEFT, SIZE[1] - BOTTOM, SIZE[0] - RIGHT, TOP

    def y_of(value: float) -> float:
        return y0 - (y0 - y1) * value / y_max

    for index in range(round(y_max / step) + 1):
        y = y_of(index * step)
        draw.line([(x0 - 10, y), (x0, y)], fill=BLACK, width=2)
        draw.text((x0 - 16, y), f"{index * step:g}", fill=BLACK, font=font, anchor="rm")
    slot = (x1 - x0) / len(groups)
    for index, (group, mean, sd) in enumerate(zip(groups, means, sds, strict=True)):
        center = x0 + slot * (index + 0.5)
        draw.rectangle([center - slot * 0.25, y_of(mean), center + slot * 0.25, y0], fill=GRAY, outline=BLACK, width=2)
        low = max(mean - sd, 0)  # the axis starts at 0
        draw.line([(center, y_of(low)), (center, y_of(mean + sd))], fill=BLACK, width=3)
        for value in (low, mean + sd):
            draw.line([(center - 20, y_of(value)), (center + 20, y_of(value))], fill=BLACK, width=3)
        draw.text((center, y0 + 20), group, fill=BLACK, font=font, anchor="mt")
    draw.line([(x0, y1), (x0, y0), (x1, y0)], fill=BLACK, width=3)

    label = table.headers[2]
    box = draw.textbbox((0, 0), label, font=font)
    text = Image.new("RGB", (round(box[2]) + 4, round(box[3]) + 4), WHITE)
    ImageDraw.Draw(text).text((2, 2), label, fill=BLACK, font=font)
    text = text.rotate(90, expand=True)
    image.paste(text, (20, (y0 + y1 - text.height) // 2))

    caption = f"{label} Scores of the {' and '.join(groups)} Groups"
    return Figure(caption=caption, path=save(image, out_dir, "chart"))


def wrap(text: str, draw: ImageDraw.ImageDraw, font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> str:
    lines = [""]
    for word in text.split():
        line = f"{lines[-1]} {word}".strip()
        if lines[-1] and draw.textlength(line, font=font) > BOX_WIDTH - 2 * PADDING:
            lines.append(word)
        else:
            lines[-1] = line
    return "\n".join(lines)


def draw_flowchart(steps: list[str], out_dir: str = "output") -> Figure:
    """Draw the steps top to bottom as boxes joined by arrows; the figure is printed after the Method."""
    font = load_font(FONT_SIZE)
    texts = [wrap(step, ImageDraw.Draw(Image.new("RGB", (1, 1))), font) for step in steps]
    heights = [LINE * (text.count("\n") + 1) + 2 * PADDING for text in texts]
    image = Image.new("RGB", (FLOW_WIDTH, sum(heights) + GAP * len(steps)), WHITE)  # GAP / 2 above and below
    draw = ImageDraw.Draw(image)
    left, center, top = (FLOW_WIDTH - BOX_WIDTH) // 2, FLOW_WIDTH // 2, GAP // 2
    for index, (text, height) in enumerate(zip(texts, heights, strict=True)):
        if index:
            draw.line([(center, top - GAP), (center, top - 14)], fill=BLACK, width=3)
            draw.polygon([(center - 12, top - 18), (center + 12, top - 18), (center, top)], fill=BLACK)
        draw.rectangle([left, top, left + BOX_WIDTH, top + height], outline=BLACK, width=3)
        draw.multiline_text(
            (center, top + height / 2), text, fill=BLACK, font=font, anchor="mm", align="center", spacing=8
        )
        top += height + GAP
    return Figure(caption="Flowchart of the Study Procedure", path=save(image, out_dir, "flowchart"), section="method")


def save(image: Image.Image, out_dir: str, name: str) -> str:
    """Save a PNG that no other paper's figure can overwrite; return its path relative to the repo root."""
    directory = ROOT / out_dir
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / f"{name}_{uuid.uuid4().hex}.png"
    image.save(file)
    return file.relative_to(ROOT).as_posix()
