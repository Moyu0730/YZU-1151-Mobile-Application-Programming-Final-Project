"""Paper data model shared by tools, agents, workflows and the web backend."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

WATERMARK = "\u672c\u6587\u7531 AI \u552c\u721b\u7522\u751f\uff0c\u5167\u5bb9\u7d14\u5c6c\u865b\u69cb"
MAX_RETRY = 2
SECTIONS = ("title", "outline", "introduction", "related_work", "method", "results", "abstract", "conclusion")

# Paper Format (README): the exporter and the web preview print exactly these strings.
BODY_SECTIONS = ("introduction", "related_work", "method", "results", "conclusion")
HEADINGS = {
    "abstract": "\u6458\u8981",
    "introduction": "\u4e00\u3001\u7dd2\u8ad6",
    "related_work": "\u4e8c\u3001\u6587\u737b\u63a2\u8a0e",
    "method": "\u4e09\u3001\u7814\u7a76\u65b9\u6cd5",
    "results": "\u56db\u3001\u7814\u7a76\u7d50\u679c",
    "conclusion": "\u4e94\u3001\u7d50\u8ad6",
    "references": "\u53c3\u8003\u6587\u737b",
}
KEYWORDS_LABEL = "\u95dc\u9375\u8a5e\uff1a"
LIST_SEPARATOR = "\u3001"
FIGURE_LABEL = "\u5716"
TABLE_LABEL = "\u8868"
CAPTION_GAP = "\u3000"  # full-width space between the number and the caption


@dataclass
class Author:
    name: str
    affiliation: str


@dataclass
class Figure:
    caption: str
    path: str


@dataclass
class Table:
    caption: str
    headers: list[str]
    rows: list[list[str]]


@dataclass
class Reference:
    authors: list[str]
    year: int
    title: str
    journal: str
    volume: int
    issue: int
    pages: str


@dataclass
class Paper:
    topic: str
    title: str = ""
    outline: str = ""
    introduction: str = ""
    related_work: str = ""
    method: str = ""
    results: str = ""
    abstract: str = ""
    conclusion: str = ""
    keywords: list[str] = field(default_factory=list)
    authors: list[Author] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)
    reviews: dict[str, str] = field(default_factory=dict)
    retries: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Paper:
        nested = {
            "authors": [Author(**item) for item in data.get("authors", [])],
            "figures": [Figure(**item) for item in data.get("figures", [])],
            "tables": [Table(**item) for item in data.get("tables", [])],
            "references": [Reference(**item) for item in data.get("references", [])],
        }
        return cls(**{**data, **nested})


def keywords_line(keywords: list[str]) -> str:
    return KEYWORDS_LABEL + LIST_SEPARATOR.join(keywords)


def figure_caption(number: int, caption: str) -> str:
    return f"{FIGURE_LABEL} {number}{CAPTION_GAP}{caption}"


def table_caption(number: int, caption: str) -> str:
    return f"{TABLE_LABEL} {number}{CAPTION_GAP}{caption}"
