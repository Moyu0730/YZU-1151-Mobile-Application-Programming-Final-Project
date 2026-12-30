r"""Equations in the paper text: `$$t=(a-b)/sqrt(c^2/n)$$` on a line of its own, `$n_T$` for a symbol in a sentence.

`parse` turns the plain notation into a tree that the exporter draws as a Word equation; assets/js/index.js has the
same parser for the preview. `tidy` cleans what a writer returns: LaTeX habits, and spaces inside equations.
"""

import re
from typing import Any

DISPLAY = re.compile(r"^\$\$([^$]+)\$\$$")
INLINE = re.compile(r"(?<!\$)\$([^$\n]+)\$(?![\d$])")  # "$5 and $6" is money
TOKEN = re.compile(r"\s*(\d+(?:\.\d+)?%?|\.\d+|[A-Za-z\u0391-\u03c9]+|[-+*/=<>()^_,\u2212\u00d7\u00b7\u2264\u2265])")
MAX_WIDTH = 35  # digits; what fits between the edge of a column and the number of the equation
PRINTED = {"*": "\u00d7", "-": "\u2212"}  # typed sign -> printed sign
SIGNS = frozenset("+-*=<>,\u2212\u00d7\u00b7\u2264\u2265")
LATEX = {
    r"\times": "\u00d7",
    "*": "\u00d7",
    r"\cdot": "\u00b7",
    r"\leq": "\u2264",
    r"\geq": "\u2265",
    r"\le": "\u2264",
    r"\ge": "\u2265",
}

# A node is ["num" | "name" | "op", text], ["row", *nodes], ["frac", top, bottom], ["sqrt", node],
# ["paren", node] or ["script", base, sub or None, sup or None].
Node = list[Any]


def _bare(node: Node) -> Node:
    """Drop the brackets that a fraction line, a root or an index makes needless."""
    inner: Node = node[1]
    return inner if node[0] == "paren" else node


class _Parser:
    def __init__(self, text: str) -> None:
        self.tokens: list[str] = []
        text, position = text.strip(), 0
        while position < len(text):
            match = TOKEN.match(text, position)
            if match is None:
                raise ValueError(f"Unexpected character in the equation: {text[position:]}")
            self.tokens.append(match[1])
            position = match.end()
        self.tokens.reverse()  # the next token is the last item

    def next(self) -> str:
        return self.tokens[-1] if self.tokens else ""

    def row(self) -> Node:
        items: list[Node] = []
        while self.next() not in ("", ")"):
            if self.next() in SIGNS:
                sign = self.tokens.pop()
                items.append(["op", PRINTED.get(sign, sign)])
            elif self.next() == "/":
                self.tokens.pop()
                if not items or items[-1][0] == "op":
                    raise ValueError("A fraction needs something above the line")
                items.append(["frac", _bare(items.pop()), _bare(self.factor())])
            else:
                items.append(self.factor())
        if not items or items[-1][0] == "op":
            raise ValueError("Something is missing in the equation")
        return items[0] if len(items) == 1 else ["row", *items]

    def factor(self) -> Node:
        base = self.atom()
        scripts: dict[str, Node] = {}
        while self.next() in ("_", "^"):
            mark = self.tokens.pop()
            if mark in scripts:
                raise ValueError("Two indices of the same kind")
            scripts[mark] = _bare(self.atom())
        return ["script", base, scripts.get("_"), scripts.get("^")] if scripts else base

    def atom(self) -> Node:
        part = self.next()
        if not part or part in SIGNS or part in ")/^_":
            raise ValueError("Something is missing in the equation")
        self.tokens.pop()
        if part == "(":
            node = self.row()
            if self.next() != ")":
                raise ValueError("A bracket is not closed")
            self.tokens.pop()
            return ["paren", node]
        if part == "sqrt" and self.next() == "(":
            return ["sqrt", _bare(self.atom())]
        return ["num" if part[0].isdigit() or part[0] == "." else "name", part]


def parse(text: str) -> Node:
    """Read an equation; raise ValueError when it does not follow the notation."""
    parser = _Parser(text)
    node = parser.row()
    if parser.tokens:
        raise ValueError("A bracket is not opened")
    return node


def display(line: str) -> str | None:
    """The equation of a line that holds nothing else and can be read; None for any other line."""
    match = DISPLAY.match(line.strip())
    if match is None:
        return None
    try:
        parse(match[1])
    except ValueError:
        return None
    return match[1]


def _width(node: Node) -> float:
    """About how wide a part is printed, in digits."""
    kind, *parts = node
    if kind in ("num", "name"):
        return len(parts[0])
    if kind == "op":
        return 1.8  # with the space around it
    widths = [_width(part) for part in parts if part]
    if kind == "frac":
        return max(widths)
    if kind == "script":
        return widths[0] + 0.7 * max(widths[1:])
    return sum(widths) + (0 if kind == "row" else 2)  # the brackets or the root


def too_wide(text: str) -> str | None:
    """The first display equation of a text that would run out of its column."""
    lines = filter(None, map(display, text.splitlines()))
    return next((line for line in lines if _width(parse(line)) > MAX_WIDTH), None)


def _clean(body: str) -> str:
    """The plain notation of an equation written with LaTeX commands or spaces."""
    body = re.sub(r"\\(?:left|right|text|mathrm|quad|[,;!])", "", body)
    changed = ""
    while changed != body:  # innermost fractions first
        changed, body = body, re.sub(r"\\d?frac\{([^{}]*)\}\{([^{}]*)\}", r"(\1)/(\2)", body)
    for command, sign in LATEX.items():
        body = body.replace(command, sign)
    body = body.replace("\\", "").translate(str.maketrans("[]{}", "()()"))
    return re.sub(r"\s+", "", body).rstrip(".,;")


def tidy(text: str) -> str:
    """Give every display equation its own line, and take LaTeX commands and spaces out of all equations."""
    text = re.sub(r"\\\[(.+?)\\\]", r"$$\1$$", text, flags=re.DOTALL)
    text = re.sub(r"\\\((.+?)\\\)", r"$\1$", text)
    text = re.sub(r"[ \t]*\$\$([^$]+)\$\$[.,;]?[ \t]*", lambda match: f"\n$${_clean(match[1])}$$\n", text)
    text = INLINE.sub(lambda match: f"${_clean(match[1])}$", text)
    # Statistics such as M=5.21 are equations as well.
    text = re.sub(r"[ \t]*([=<>\u2264\u2265\u00d7\u00f7])[ \t]*", r"\1", text)
    text = re.sub(r"(?<=\d),(?=p[=<>])", ", ", text)  # the writers drop this space as well
    return re.sub(r"\n\s*\n", "\n\n", text).strip()
