"""Lay the exported paper out with Microsoft Word: no empty space above a figure that starts a new column.

Word moves a figure that does not fit to the next column and leaves the rest of the column empty. Journals fill
that space with the text that follows, so the figure tops the next column in the middle of the text. Word cannot do
that by itself: this module measures the lines Word laid out and moves the ones that fit in front of the figure.
"""

import importlib
import re
from bisect import bisect_left
from pathlib import Path
from typing import Any

from core.paper import HAN

# Word constants (the generated ones need a type library cache on every machine).
HORIZONTAL, VERTICAL, PAGE = 5, 6, 3  # wdHorizontal/VerticalPositionRelativeToPage, wdActiveEndPageNumber
NO_ALERTS, PRINT_VIEW, PDF_FORMAT, DISCARD = 0, 3, 17, 0
DISPLAY = 0  # wdOMathDisplay, an equation on its own line
LINE_FACTOR = 1.15  # height of a single-spaced Times New Roman line in font sizes
CHINESE_LINE_FACTOR = 1.3  # the same for PMingLiU
INDEX_SHIFT = 5  # points; an index in an equation sits a little off its line, the next line is further
LINE_WORDS = 16  # more than a line of a column holds
MIN_LINES = 2  # as Word's widow control: never one line of a paragraph alone
SHORT_TAIL = 130  # points; about 12 lines alone on the last page look like a mistake
SMALLER = 0.88  # of the figure size, tried to take such lines back to the page before
WORD = rf"[{HAN}]|[^ {HAN}]*[^ \s{HAN}]"  # a line can start with any Chinese character
MAX_MOVES = 60  # a paper needs about one per figure; ends the loop if Word never settles


def lines_to_move(room: int, starts: list[tuple[int, bool]], total: int) -> int:
    """How many lines of a paragraph go into `room` lines: all of them, or a part that ends between two words.

    `starts` holds (offset, whether a word is hyphenated across the start) of the lines; both parts keep MIN_LINES.
    """
    if total <= room:
        return total
    count = min(room, total - MIN_LINES)
    while count >= MIN_LINES and starts[count][1]:
        count -= 1
    return count if count >= MIN_LINES else 0


def line_height(paragraph: Any) -> float:
    """The height in points of a line of a paragraph; one Chinese character is enough to make it higher."""
    factor = CHINESE_LINE_FACTOR if re.search(f"[{HAN}]", paragraph.Text or "") else LINE_FACTOR
    return float(paragraph.Characters.Last.Font.Size * factor)


class _Layout:
    def __init__(self, document: Any) -> None:
        self.document = document
        page = document.PageSetup
        self.middle = page.PageWidth / 2
        self.bottom = page.PageHeight - page.BottomMargin
        self.floats = self._find_floats()

    def _find_floats(self) -> list[list[int]]:
        """[start, end] of every figure (image, caption) and table (caption, grid, spacer), in reading order."""
        floats = []
        for shape in self.document.InlineShapes:
            image = shape.Range.Paragraphs(1)
            floats.append([image.Range.Start, image.Next().Range.End])
        for table in self.document.Tables:
            caption = table.Range.Paragraphs(1).Previous()
            spacer = self.document.Range(table.Range.End, table.Range.End).Paragraphs(1)
            floats.append([caption.Range.Start, spacer.Range.End])
        return sorted(floats)

    def place(self, offset: int) -> tuple[tuple[int, bool], float]:
        """The (page, right column?) of a character and the top of its line in points."""
        spot = self.document.Range(offset, offset)
        return (spot.Information(PAGE), spot.Information(HORIZONTAL) > self.middle), spot.Information(VERTICAL)

    def room_above(self, start: int) -> float:
        """The empty height left in the previous column when the block at `start` begins a new one."""
        last = self.document.Range(start - 1, start - 1).Paragraphs(1)
        column, top = self.place(start - 1)
        if self.place(start)[0] == column:
            return 0
        return float(self.bottom - top - line_height(last.Range) - last.SpaceAfter)

    def equation_height(self, paragraph: Any) -> float:
        """The height of an equation from its top to the top of the text below; 0 when a column ends in between."""
        column, top = self.place(paragraph.Range.Start)
        below, bottom = self.place(paragraph.Range.End)
        return bottom - top if below == column else 0

    def text(self, start: int, end: int) -> str:
        """The text of a paragraph with one character for every position Word counts."""

        def plain(first: int, last: int) -> str:
            # An italic letter of an equation takes two positions.
            return re.sub("[\U00010000-\U0010ffff]", "xx", self.document.Range(first, last).Text or "")

        text = ""
        for link in self.document.Range(start, end).Fields:  # Word leaves the label of a link out of Range.Text
            first, last = link.Code.Start - 1, link.Result.End + 1
            text += plain(start, first) + "x" * (last - first)  # a part of its word: never cut inside a link
            start = last
        return text + plain(start, end)

    def lines(self, start: int, end: int, most: int) -> list[tuple[int, bool]]:
        """The first `most` lines of a paragraph as (offset of the first word that is whole or new, hyphenated?)."""

        def height(offset: int) -> float:
            return float(self.document.Range(offset, offset).Information(VERTICAL))

        def leaves(word: tuple[int, int]) -> bool:
            """Whether a word ends on another line; a new line, column or page always changes the height."""
            return abs(height(word[1]) - line) > INDEX_SHIFT

        text = self.text(start, end)
        words = [(start + match.start(), start + match.end() - 1) for match in re.finditer(WORD, text)]
        lines, line, index = [(start, False)], height(start), 0
        while index < len(words) and len(lines) <= most:
            near = words[index : index + LINE_WORDS]  # asking Word is slow: search instead of reading every word
            index += bisect_left(near, True, key=leaves)
            if index == len(words) or not leaves(words[index]):
                continue
            first, last = words[index]
            hyphenated = abs(height(first) - line) <= INDEX_SHIFT
            lines.append((first, hyphenated))
            line = height(last if hyphenated else first)
            index += hyphenated
        return lines

    def move(self, start: int, end: int, target: int) -> None:
        """Move whole paragraphs in front of the block at `target`."""
        length = end - start
        # Word drops the link targets of text it moves, and stretches one that starts where text is put in.
        block = self.document.Range(target, target).Paragraphs(1).Range
        targets = [(mark.Name, target + length) for mark in block.Bookmarks]
        targets += [(mark.Name, mark.Start - start + target) for mark in self.document.Range(start, end).Bookmarks]
        self.document.Range(target, target).InsertParagraphBefore()  # keeps the block's own format out of the text
        self.document.Range(target, target).FormattedText = self.document.Range(start + 1, end + 1).FormattedText
        self.document.Range(target + length, target + length + 1).Delete()
        self.document.Range(start + length, end + length).Delete()
        for name, spot in targets:
            self.document.Bookmarks.Add(name, self.document.Range(spot, spot))
        for float_ in self.floats:
            if target <= float_[0] < start:
                float_[0] += length
                float_[1] += length

    def split(self, offset: int, space: bool) -> int:
        """End a paragraph after the line before `offset`, still justified; return where the new one starts.

        The end takes the place of the `space` between the two lines; Chinese has none.
        """
        # A line break justifies the line; the paragraph mark after it takes a line of its own, one point high.
        self.document.Range(offset - space, offset).Text = "\v\r"
        start = offset - space + 2
        self.document.Range(start - 1, start).Font.Size = 1
        rest = self.document.Range(start, start).Paragraphs(1)
        rest.FirstLineIndent = 0
        rest.SpaceBefore = 0
        for block in self.floats:
            if block[0] >= offset:
                block[0] += start - offset
                block[1] += start - offset
        return start

    def fill(self, index: int) -> bool:
        """Move the text that fits in the empty space before a float; return whether something moved."""
        start, end = self.floats[index]
        room = self.room_above(start)
        for block in self.floats[index + 1 :]:  # floats in a row move together
            if block[0] == end:
                end = block[1]
        if end >= self.document.Content.End - 1:
            return False
        text = self.document.Range(end, end).Paragraphs(1)
        first = text.Range.Start
        room -= 1.5  # the paragraph mark after a split
        if text.KeepWithNext:  # a heading moves together with the first lines of its section
            room -= text.SpaceBefore + line_height(text.Range) + text.SpaceAfter
            text = text.Next()
        following = text.Range
        if following.OMaths.Count and following.OMaths(1).Type == DISPLAY:  # an equation on its own line moves whole
            if not 0 < self.equation_height(text) <= room:
                return False
            self.move(first, following.End, start)
            return True
        lines = int(room / line_height(following))
        if lines < MIN_LINES:
            return False
        starts = self.lines(following.Start, following.End - 1, lines + MIN_LINES)
        count = lines_to_move(lines, starts, len(starts))
        if not count:
            return False
        stop = following.End
        if count < len(starts):
            offset = starts[count][0]
            around = self.document.Range(offset - 1, offset + 1).Text or ""
            if not around.startswith(" ") and not re.search(f"[{HAN}]", around):
                return False
            stop = self.split(offset, around.startswith(" "))
        self.move(first, stop, start)
        return True

    def fill_columns(self) -> None:
        moves = 0
        for index in range(len(self.floats)):
            while moves < MAX_MOVES and self.fill(index):
                moves += 1

    def shrink_figures(self, scale: float) -> None:
        for shape in self.document.InlineShapes:
            shape.Width, shape.Height = shape.Width * scale, shape.Height * scale

    def has_short_tail(self) -> bool:
        """Whether the last page holds only a few lines."""
        (page, right), top = self.place(self.document.Content.End - 1)
        return page > 1 and not right and top - self.document.PageSetup.TopMargin < SHORT_TAIL


def _lay_out(word: Any, path: Path, scale: float = 1) -> _Layout:
    document = word.Documents.Open(str(path.resolve()), AddToRecentFiles=False)
    document.ActiveWindow.View.Type = PRINT_VIEW
    layout = _Layout(document)
    if scale != 1:
        layout.shrink_figures(scale)
    document.Repaginate()
    layout.fill_columns()
    return layout


def _best_layout(word: Any, path: Path) -> Any:
    layout = _lay_out(word, path)
    for scale in (SMALLER, 1):  # back to the full size when smaller figures do not help
        if not layout.has_short_tail():
            break
        layout.document.Close(DISCARD)
        layout = _lay_out(word, path, scale)
    return layout.document


def export_pdf(docx_path: Path, pdf_path: Path, fill: bool = True) -> None:
    """Fill the columns of the Word file, save it and export the PDF; raise when Word is not available.

    Without `fill` the file is exported as it is.
    """
    com, client = importlib.import_module("pythoncom"), importlib.import_module("win32com.client")
    com.CoInitialize()  # the export runs in a worker thread
    try:
        word = client.DispatchEx("Word.Application")  # a Word of its own, never the one the user works in
        try:
            word.Visible, word.DisplayAlerts = False, NO_ALERTS
            if fill:
                document = _best_layout(word, docx_path)
                document.Save()
            else:
                document = word.Documents.Open(str(docx_path.resolve()), AddToRecentFiles=False)
            document.ExportAsFixedFormat(str(pdf_path.resolve()), PDF_FORMAT)
            document.Close(DISCARD)
        finally:
            word.Quit(DISCARD)
    finally:
        com.CoUninitialize()
