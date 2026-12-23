"""Paper data model shared by tools, agents, workflows and the web backend."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

WATERMARK = "\u672c\u6587\u7531 AI \u552c\u721b\u7522\u751f\uff0c\u5167\u5bb9\u7d14\u5c6c\u865b\u69cb"
MAX_RETRY = 2
SECTIONS = ("title", "outline", "related_work", "method", "results", "abstract", "conclusion")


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
