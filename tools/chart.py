"""Draw the figures every paper has: two diagrams for the Method and three charts of the fake data for the Results."""

import math
import re
import uuid
from pathlib import Path
from statistics import median, quantiles

from PIL import Image, ImageDraw, ImageFont

from core.paper import HAN, Figure, Table

ROOT = Path(__file__).resolve().parent.parent
SIZE = (900, 640)  # printed one column wide, so the text stays readable
LEFT, RIGHT, TOP, BOTTOM = 160, 60, 50, 120  # plot margins in px
X0, Y0, X1, Y1 = LEFT, SIZE[1] - BOTTOM, SIZE[0] - RIGHT, TOP  # the corners of the plot
FONT_SIZE = 32
BLACK, GRAY, WHITE = (0, 0, 0), (170, 170, 170), (255, 255, 255)
TICKS = 5
FLOW_WIDTH, BOX_WIDTH, PADDING, GAP, LINE = 880, 760, 24, 80, 40  # flowchart layout in px


def load_font(size: int, italic: bool = False, text: str = "") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        if re.search(f"[{HAN}]", text):  # Times New Roman prints boxes for Chinese
            return ImageFont.truetype("mingliu.ttc", size)
        return ImageFont.truetype("timesi.ttf" if italic else "times.ttf", size)
    except OSError:
        return ImageFont.load_default(size)


def tick_step(top: float) -> float:
    """The smallest 1, 2, 2.5 or 5 times a power of ten that covers `top` in at most TICKS steps."""
    magnitude = 10.0 ** math.floor(math.log10(top / TICKS))
    return next(f * magnitude for f in (1, 2, 2.5, 5, 10) if f * magnitude * TICKS >= top)


def draw_frame(step: float, y_max: float, label: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """Start a plot: the axes, the y ticks from 0 to `y_max` and the rotated y label."""
    image = Image.new("RGB", SIZE, WHITE)
    draw = ImageDraw.Draw(image)
    font = load_font(FONT_SIZE)
    for index in range(round(y_max / step) + 1):
        y = y_of(index * step, y_max)
        draw.line([(X0 - 10, y), (X0, y)], fill=BLACK, width=2)
        draw.text((X0 - 16, y), f"{index * step:g}", fill=BLACK, font=font, anchor="rm")
    draw.line([(X0, Y1), (X0, Y0), (X1, Y0)], fill=BLACK, width=3)

    box = draw.textbbox((0, 0), label, font=font)
    text = Image.new("RGB", (round(box[2]) + 4, round(box[3]) + 4), WHITE)
    ImageDraw.Draw(text).text((2, 2), label, fill=BLACK, font=font)
    text = text.rotate(90, expand=True)
    image.paste(text, (20, (Y0 + Y1 - text.height) // 2))
    return image, draw


def y_of(value: float, y_max: float) -> float:
    return Y0 - (Y0 - Y1) * max(value, 0) / y_max  # the axis starts at 0


def draw_whisker(draw: ImageDraw.ImageDraw, center: float, low: float, high: float) -> None:
    draw.line([(center, low), (center, high)], fill=BLACK, width=3)
    for y in (low, high):
        draw.line([(center - 20, y), (center + 20, y)], fill=BLACK, width=3)


def draw_chart(table: Table, out_dir: str = "output") -> Figure:
    """Draw the means with one-SD error bars and return the figure with its repo-relative path."""
    groups = [row[0] for row in table.rows]
    means = [float(row[2]) for row in table.rows]
    sds = [float(row[3]) for row in table.rows]
    top = max(m + s for m, s in zip(means, sds, strict=True))
    step = tick_step(top)
    y_max = step * math.ceil(top / step)
    label = table.headers[2]
    image, draw = draw_frame(step, y_max, label)
    slot = (X1 - X0) / len(groups)
    for index, (group, mean, sd) in enumerate(zip(groups, means, sds, strict=True)):
        center = X0 + slot * (index + 0.5)
        box = [center - slot * 0.25, y_of(mean, y_max), center + slot * 0.25, Y0]
        draw.rectangle(box, fill=GRAY, outline=BLACK, width=2)
        draw_whisker(draw, center, y_of(mean - sd, y_max), y_of(mean + sd, y_max))
        draw.text((center, Y0 + 20), group, fill=BLACK, font=load_font(FONT_SIZE), anchor="mt")
    caption = f"{label} Scores of the {' and '.join(groups)} Groups"
    facts = ", ".join(f"{group} {mean:.2f} (SD={sd:.2f})" for group, mean, sd in zip(groups, means, sds, strict=True))
    description = f"Bars of the {label} per group with error bars of one SD: {facts}."
    return Figure(caption=caption, path=save(image, out_dir, "chart"), description=description)


def draw_distribution(values: dict[str, list[float]], out_dir: str = "output") -> Figure:
    """Draw a box plot per group (median, quartiles, minimum and maximum) with every score beside it."""
    top = max(max(scores) for scores in values.values())
    step = tick_step(top)
    y_max = step * math.ceil(top / step)
    image, draw = draw_frame(step, y_max, "Score")
    slot = (X1 - X0) / len(values)
    facts = []
    for index, (group, scores) in enumerate(values.items()):
        center = X0 + slot * (index + 0.4)
        quartiles = quantiles(scores, n=4)
        low, middle, high = (y_of(value, y_max) for value in quartiles)
        facts.append(
            f"{group}: median {quartiles[1]:.2f}, quartiles {quartiles[0]:.2f} and {quartiles[2]:.2f}, "
            f"range {min(scores):.2f} to {max(scores):.2f}"
        )
        draw_whisker(draw, center, y_of(min(scores), y_max), y_of(max(scores), y_max))
        draw.rectangle([center - slot * 0.15, high, center + slot * 0.15, low], fill=GRAY, outline=BLACK, width=2)
        draw.line([(center - slot * 0.15, middle), (center + slot * 0.15, middle)], fill=BLACK, width=5)
        for number, score in enumerate(scores):
            x, y = center + slot * 0.28 + number % 5 * 10, y_of(score, y_max)  # 5 lanes keep the dots apart
            draw.ellipse([x - 5, y - 5, x + 5, y + 5], outline=BLACK, width=2)
        draw.text((X0 + slot * (index + 0.5), Y0 + 20), group, fill=BLACK, font=load_font(FONT_SIZE), anchor="mt")
    caption = f"Distribution of the {' and '.join(values)} Scores"
    description = f"A box plot per group with every score as a dot. {'; '.join(facts)}."
    return Figure(caption=caption, path=save(image, out_dir, "distribution"), description=description)


def draw_cumulative(values: dict[str, list[float]], out_dir: str = "output") -> Figure:
    """Draw the share of each group at or below every score, one step line per group."""
    image, draw = draw_frame(0.25, 1, "Cumulative Proportion")
    font = load_font(FONT_SIZE)
    lowest, highest = (pick(pick(scores) for scores in values.values()) for pick in (min, max))
    step = tick_step(highest - lowest)
    first, last = math.floor(lowest / step), math.ceil(highest / step)

    def x_of(score: float) -> float:
        return X0 + (X1 - X0) * (score / step - first) / (last - first)

    for tick in range(first, last + 1):
        x = x_of(tick * step)
        draw.line([(x, Y0), (x, Y0 + 10)], fill=BLACK, width=2)
        draw.text((x, Y0 + 16), f"{tick * step:g}", fill=BLACK, font=font, anchor="mt")
    draw.text(((X0 + X1) / 2, Y0 + 66), "Score", fill=BLACK, font=font, anchor="mt")
    for index, (group, scores) in enumerate(values.items()):
        color, width = ((GRAY, 8), (BLACK, 4))[index % 2]
        points = [(float(X0), float(Y0))]
        for number, score in enumerate(sorted(scores), start=1):
            points += [(x_of(score), points[-1][1]), (x_of(score), y_of(number / len(scores), 1))]
        draw.line([*points, (X1, Y1)], fill=color, width=width)
        y = Y1 + 30 + index * 44
        draw.line([(X0 + 24, y), (X0 + 74, y)], fill=color, width=width)
        draw.text((X0 + 88, y), group, fill=BLACK, font=font, anchor="lm")
    caption = f"Cumulative Proportion of the {' and '.join(values)} Scores"
    middle = median(score for scores in values.values() for score in scores)
    shares = " and ".join(
        f"{sum(score <= middle for score in scores) / len(scores):.0%} of the {group} group"
        for group, scores in values.items()
    )
    description = (
        "A step line per group with the share of its scores at or below each score; a line further right means "
        f"higher scores. At {middle:.2f}, the median of all scores, {shares} are at or below it."
    )
    return Figure(caption=caption, path=save(image, out_dir, "cumulative"), description=description)


def draw_allocation(table: Table, measure: str, out_dir: str = "output") -> Figure:
    """Draw how the sample splits into the groups of the table and is compared on the outcome score."""
    image = Image.new("RGB", (SIZE[0], 500), WHITE)
    draw = ImageDraw.Draw(image)
    font, italic = load_font(FONT_SIZE, text=measure), load_font(FONT_SIZE, italic=True)
    middle, height = SIZE[0] // 2, 104

    def draw_box(center: float, top: float, width: float, text: str) -> None:
        draw.rectangle([center - width / 2, top, center + width / 2, top + height], outline=BLACK, width=3)
        lines = wrap(text, draw, font, width).split("\n")
        for number, line in enumerate(lines):
            parts = re.split(r"\b([Nn])(?==|$)", line)  # every second part is a symbol, italic as in the text
            fonts = [italic if index % 2 else font for index in range(len(parts))]
            widths = [draw.textlength(part, font=face) for part, face in zip(parts, fonts, strict=True)]
            x = center - sum(widths) / 2
            y = top + height / 2 + (number - (len(lines) - 1) / 2) * LINE
            for part, face, part_width in zip(parts, fonts, widths, strict=True):
                draw.text((x, y), part, fill=BLACK, font=face, anchor="lm")
                x += part_width + (3 if face is italic else 0)  # its slant must not touch the sign

    total = sum(int(row[1]) for row in table.rows)
    draw_box(middle, 20, 480, f"Full sample (N={total})")
    slot = SIZE[0] / len(table.rows)
    for index, row in enumerate(table.rows):
        center = slot * (index + 0.5)
        draw_arrow(draw, (middle, 20 + height), (center, 196))
        draw_box(center, 196, slot - 60, f"{row[0]} group (n={row[1]})")
        draw_arrow(draw, (center, 196 + height), (middle, 372))
    draw_box(middle, 372, 620, f"Groups compared on the {measure}")
    description = "How the whole sample splits into the groups, with n per group, and which score both are compared on."
    path = save(image, out_dir, "allocation")
    return Figure("Allocation of the Sample to the Groups", path, section="method", description=description)


def draw_arrow(draw: ImageDraw.ImageDraw, start: tuple[float, float], end: tuple[float, float]) -> None:
    """Draw an arrow that leaves `start` and enters `end` vertically, with its turn halfway."""
    half = (start[1] + end[1]) / 2
    draw.line([start, (start[0], half), (end[0], half), (end[0], end[1] - 14)], fill=BLACK, width=3)
    draw.polygon([(end[0] - 12, end[1] - 18), (end[0] + 12, end[1] - 18), end], fill=BLACK)


def wrap(
    text: str, draw: ImageDraw.ImageDraw, font: ImageFont.FreeTypeFont | ImageFont.ImageFont, width: float = BOX_WIDTH
) -> str:
    lines = [""]
    for word in re.findall(rf" ?(?:[{HAN}]|[^\s{HAN}]+)", " ".join(text.split())):
        line = lines[-1] + word
        if lines[-1] and draw.textlength(line, font=font) > width - 2 * PADDING:
            lines.append(word.strip())
        else:
            lines[-1] = line
    return "\n".join(lines)


def draw_flowchart(steps: list[str], out_dir: str = "output") -> Figure:
    """Draw the steps top to bottom as boxes joined by arrows; the figure is printed after the Method."""
    font = load_font(FONT_SIZE, text="".join(steps))
    texts = [wrap(step, ImageDraw.Draw(Image.new("RGB", (1, 1))), font) for step in steps]
    heights = [LINE * (text.count("\n") + 1) + 2 * PADDING for text in texts]
    image = Image.new("RGB", (FLOW_WIDTH, sum(heights) + GAP * len(steps)), WHITE)  # GAP / 2 above and below
    draw = ImageDraw.Draw(image)
    left, center, top = (FLOW_WIDTH - BOX_WIDTH) // 2, FLOW_WIDTH // 2, GAP // 2
    for index, (text, height) in enumerate(zip(texts, heights, strict=True)):
        if index:
            draw_arrow(draw, (center, top - GAP), (center, top))
        draw.rectangle([left, top, left + BOX_WIDTH, top + height], outline=BLACK, width=3)
        draw.multiline_text(
            (center, top + height / 2), text, fill=BLACK, font=font, anchor="mm", align="center", spacing=8
        )
        top += height + GAP
    description = f"The {len(steps)} steps of the procedure in order, one box per step."
    path = save(image, out_dir, "flowchart")
    return Figure("Flowchart of the Study Procedure", path, section="method", description=description)


def save(image: Image.Image, out_dir: str, name: str) -> str:
    """Save a PNG that no other paper's figure can overwrite; return its path relative to the repo root."""
    directory = ROOT / out_dir
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / f"{name}_{uuid.uuid4().hex}.png"
    image.save(file)
    return file.relative_to(ROOT).as_posix()
