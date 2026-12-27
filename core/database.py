"""The paper library: every generated paper with its reviews, send-backs and files, in one SQLite file."""

import json
import mimetypes
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

PATH = Path(__file__).resolve().parent.parent / "papers.db"  # git-ignored: every computer has its own library

# auto_vacuum gives the space of a deleted paper back; it only counts before the first table is made.
SCHEMA = """
PRAGMA auto_vacuum = FULL;
CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    title TEXT NOT NULL,
    absurdity TEXT NOT NULL,
    created REAL NOT NULL,             -- seconds since 1970
    error TEXT,                        -- why the run failed; NULL for a finished paper
    starred INTEGER NOT NULL DEFAULT 0,
    content TEXT NOT NULL              -- Paper.to_dict() as JSON
);
CREATE TABLE IF NOT EXISTS reviews (
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    round INTEGER NOT NULL,
    reviewer TEXT NOT NULL,
    score INTEGER,
    verdict TEXT NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (paper_id, round, reviewer)
);
CREATE TABLE IF NOT EXISTS send_backs (
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    section TEXT NOT NULL,
    feedback TEXT NOT NULL,
    PRIMARY KEY (paper_id, number)
);
CREATE TABLE IF NOT EXISTS files (
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    name TEXT NOT NULL,                -- paper.docx, paper.pdf, figure_1.png, ...
    data BLOB NOT NULL,
    PRIMARY KEY (paper_id, name)
);
"""


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """A connection whose changes are all kept, or none of them after an error."""
    with closing(sqlite3.connect(PATH)) as connection:
        connection.row_factory = sqlite3.Row
        connection.executescript(SCHEMA)
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection


def save_paper(
    paper_id: str,
    created: float,
    content: dict[str, Any],
    reviews: list[list[dict[str, Any]]],
    send_backs: list[dict[str, Any]],
    files: dict[str, bytes],
    error: str | None = None,
) -> None:
    """Store one run; `reviews` holds the reviews of every round."""
    with _connect() as db:
        db.execute(
            "INSERT INTO papers (id, topic, title, absurdity, created, error, content) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                paper_id,
                content["topic"],
                content["title"],
                content["absurdity"],
                created,
                error,
                json.dumps(content),
            ),
        )
        db.executemany(
            "INSERT INTO reviews VALUES (?, ?, ?, ?, ?, ?)",
            [
                (paper_id, number, item["reviewer"], item["score"], item["verdict"], item["text"])
                for number, items in enumerate(reviews, start=1)
                for item in items
            ],
        )
        db.executemany(
            "INSERT INTO send_backs VALUES (?, ?, ?, ?)",
            [
                (paper_id, number, item["section"], item["feedback"] or "")
                for number, item in enumerate(send_backs, start=1)
            ],
        )
        db.executemany("INSERT INTO files VALUES (?, ?, ?)", [(paper_id, *item) for item in files.items()])


def list_papers() -> list[dict[str, Any]]:
    """Every paper without its content, newest first; the score is the average of the last review round."""
    with _connect() as db:
        rows = db.execute("""
            SELECT id, topic, title, absurdity, created, error, starred,
                (SELECT avg(score) FROM reviews WHERE paper_id = papers.id
                    AND round = (SELECT max(round) FROM reviews WHERE paper_id = papers.id)) AS score,
                (SELECT json_group_array(section) FROM send_backs WHERE paper_id = papers.id) AS sent_back
            FROM papers ORDER BY created DESC
        """).fetchall()
    return [
        {**row, "starred": bool(row["starred"]), "sent_back": json.loads(row["sent_back"])} for row in map(dict, rows)
    ]


def load_paper(paper_id: str) -> dict[str, Any] | None:
    """The content, the reviews and the send-backs of one paper."""
    with _connect() as db:
        row = db.execute("SELECT content FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if row is None:
            return None
        reviews = db.execute(
            "SELECT round, reviewer, score, verdict, text FROM reviews WHERE paper_id = ? ORDER BY round, rowid",
            (paper_id,),
        ).fetchall()
        send_backs = db.execute(
            "SELECT section, feedback FROM send_backs WHERE paper_id = ? ORDER BY number", (paper_id,)
        ).fetchall()
    return {
        "paper": json.loads(row["content"]),
        "reviews": [dict(item) for item in reviews],
        "send_backs": [dict(item) for item in send_backs],
    }


def load_file(paper_id: str, name: str) -> tuple[bytes, str, str] | None:
    """(data, media type, topic of the paper) of one stored file."""
    with _connect() as db:
        row = db.execute(
            "SELECT data, topic FROM files JOIN papers ON papers.id = paper_id WHERE paper_id = ? AND name = ?",
            (paper_id, name),
        ).fetchone()
    return row and (row["data"], mimetypes.guess_type(name)[0] or "application/octet-stream", row["topic"])


def star_paper(paper_id: str, starred: bool) -> bool:
    """Set or clear the star; return whether the paper exists."""
    with _connect() as db:
        return db.execute("UPDATE papers SET starred = ? WHERE id = ?", (starred, paper_id)).rowcount > 0


def delete_paper(paper_id: str) -> bool:
    """Delete a paper with everything that belongs to it; return whether it existed."""
    with _connect() as db:
        return db.execute("DELETE FROM papers WHERE id = ?", (paper_id,)).rowcount > 0
