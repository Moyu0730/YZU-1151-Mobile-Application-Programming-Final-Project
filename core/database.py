"""One SQLite file: the accounts, and for each its papers with reviews, send-backs and files, chat and notes."""

import contextlib
import hashlib
import hmac
import json
import mimetypes
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PATH = Path(__file__).resolve().parent.parent / "papers.db"  # git-ignored: every computer has its own library

# auto_vacuum gives the space of a deleted paper back; it only counts before the first table is made.
SCHEMA = """
PRAGMA auto_vacuum = FULL;
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    salt BLOB NOT NULL,
    password BLOB NOT NULL,            -- scrypt hash; empty for a guest, which no password matches
    guest INTEGER NOT NULL DEFAULT 0   -- deleted with everything it made when its sign-in ends
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,            -- hash of the cookie, so the file alone lets nobody in
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL,                -- user or assistant
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    text TEXT NOT NULL                 -- what the assistant remembers about the user
);
CREATE TABLE IF NOT EXISTS outputs (   -- files of guests outside this database; kept until they are deleted too
    path TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    modified INTEGER NOT NULL          -- another paper may take the name later
);
CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,  -- NULL: made before there were accounts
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


SESSION_SECONDS = 30 * 24 * 3600
GUEST_SECONDS = 24 * 3600
# Columns that tables made by an older version lack.
ADDED = {"papers": "user_id INTEGER REFERENCES users(id)", "users": "guest INTEGER NOT NULL DEFAULT 0"}


@dataclass(frozen=True)
class User:
    id: int
    name: str
    guest: bool = False


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """A connection whose changes are all kept, or none of them after an error."""
    with closing(sqlite3.connect(PATH)) as connection:
        connection.row_factory = sqlite3.Row
        connection.executescript(SCHEMA)
        for table, column in ADDED.items():
            if column.split()[0] not in {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}:
                with contextlib.suppress(sqlite3.OperationalError):  # another request has just added it
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection


def _hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def add_user(name: str, password: str) -> User | None:
    """Make an account, or return None when the name is taken. The first one gets the papers without an owner."""
    salt = secrets.token_bytes(16)
    hashed = _hash_password(password, salt)
    try:
        with _connect() as db:
            user_id = db.execute(
                "INSERT INTO users (name, salt, password) VALUES (?, ?, ?)", (name, salt, hashed)
            ).lastrowid
            db.execute("UPDATE papers SET user_id = ? WHERE user_id IS NULL", (user_id,))
    except sqlite3.IntegrityError:
        return None
    assert user_id is not None  # noqa: S101 - an INSERT always sets it
    return User(user_id, name)


def check_user(name: str, password: str) -> User | None:
    """The account with this name and password."""
    with _connect() as db:
        row = db.execute("SELECT * FROM users WHERE name = ?", (name,)).fetchone()
    if row is None or not hmac.compare_digest(row["password"], _hash_password(password, row["salt"])):
        return None
    return User(row["id"], row["name"])


def _insert_session(db: sqlite3.Connection, user_id: int | None, seconds: float) -> str:
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (_hash_token(token), user_id, time.time() + seconds))
    db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
    _delete_guests(db)
    return token


def _delete_guests(db: sqlite3.Connection) -> None:
    """Delete the guests whose sign-in has ended, with everything they made."""
    gone = "SELECT id FROM users WHERE guest AND id NOT IN (SELECT user_id FROM sessions)"
    db.execute(f"DELETE FROM papers WHERE user_id IN ({gone})")  # noqa: S608 - no input; an older table has no cascade
    db.execute(f"DELETE FROM users WHERE id IN ({gone})")  # noqa: S608 - no input


def open_session(user: User, guest_token: str = "") -> str:
    """Sign the user in and return the secret token for the cookie; a guest's papers, chat and notes come along."""
    with _connect() as db:
        guest = db.execute(
            "SELECT users.id FROM sessions JOIN users ON users.id = user_id WHERE token = ? AND guest",
            (_hash_token(guest_token),),
        ).fetchone()
        if guest:
            for table in ("papers", "messages", "notes"):
                db.execute(f"UPDATE {table} SET user_id = ? WHERE user_id = ?", (user.id, guest["id"]))  # noqa: S608
            db.execute("DELETE FROM sessions WHERE user_id = ?", (guest["id"],))
        return _insert_session(db, user.id, SESSION_SECONDS)


def open_guest_session() -> str:
    """Make a guest and sign it in. Papers without an owner stay for the first real account."""
    user_id = secrets.randbits(53)  # SQLite gives the number of a deleted row to the next one, with all that has it
    with _connect() as db:
        db.execute(  # nobody can register this name: it has a space
            "INSERT INTO users (id, name, salt, password, guest) VALUES (?, ?, x'', x'', 1)",
            (user_id, f"Guest {user_id:x}"),
        )
        return _insert_session(db, user_id, GUEST_SECONDS)


def add_outputs(user_id: int, files: dict[str, int]) -> None:
    """Remember files of a guest with the time each was modified."""
    with _connect() as db:
        db.executemany(
            "INSERT OR REPLACE INTO outputs VALUES (?, ?, ?)", [(path, user_id, time) for path, time in files.items()]
        )


def outputs_without_user() -> dict[str, int]:
    """The files of the guests that are gone."""
    with _connect() as db:
        rows = db.execute("SELECT path, modified FROM outputs WHERE user_id NOT IN (SELECT id FROM users)").fetchall()
    return {row["path"]: row["modified"] for row in rows}


def forget_output(path: str) -> None:
    with _connect() as db:
        db.execute("DELETE FROM outputs WHERE path = ?", (path,))


def find_session(token: str) -> User | None:
    with _connect() as db:
        row = db.execute(
            "SELECT users.id, name, guest FROM sessions JOIN users ON users.id = user_id"
            " WHERE token = ? AND expires > ?",
            (_hash_token(token), time.time()),
        ).fetchone()
    return row and User(row["id"], row["name"], bool(row["guest"]))


def close_session(token: str) -> None:
    with _connect() as db:
        db.execute("DELETE FROM sessions WHERE token = ?", (_hash_token(token),))
        _delete_guests(db)


def add_messages(user_id: int, messages: list[tuple[str, str]]) -> None:
    """Add (role, text) pairs to the chat of the user."""
    with _connect() as db:
        db.executemany(
            "INSERT INTO messages (user_id, role, text) VALUES (?, ?, ?)", [(user_id, *item) for item in messages]
        )


def list_messages(user_id: int, limit: int = -1) -> list[dict[str, Any]]:
    """The latest messages of the chat (all without a limit), oldest first."""
    with _connect() as db:
        rows = db.execute(
            "SELECT role, text FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def clear_messages(user_id: int) -> None:
    with _connect() as db:
        db.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))


def add_note(user_id: int, text: str) -> None:
    with _connect() as db:
        db.execute("INSERT INTO notes (user_id, text) VALUES (?, ?)", (user_id, text))


def list_notes(user_id: int) -> list[dict[str, Any]]:
    with _connect() as db:
        return [dict(row) for row in db.execute("SELECT id, text FROM notes WHERE user_id = ? ORDER BY id", (user_id,))]


def delete_note(user_id: int, note_id: int) -> bool:
    """Delete a note; return whether it existed."""
    with _connect() as db:
        return db.execute("DELETE FROM notes WHERE id = ? AND user_id = ?", (note_id, user_id)).rowcount > 0


def save_paper(
    user_id: int,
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
            "INSERT INTO papers (id, user_id, topic, title, absurdity, created, error, content)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                paper_id,
                user_id,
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


def list_papers(user_id: int) -> list[dict[str, Any]]:
    """Every paper of the user without its content, newest first; the score is the average of the last review round."""
    with _connect() as db:
        rows = db.execute(
            """
            SELECT id, topic, title, absurdity, created, error, starred,
                (SELECT avg(score) FROM reviews WHERE paper_id = papers.id
                    AND round = (SELECT max(round) FROM reviews WHERE paper_id = papers.id)) AS score,
                (SELECT json_group_array(section) FROM send_backs WHERE paper_id = papers.id) AS sent_back
            FROM papers WHERE user_id = ? ORDER BY created DESC
        """,
            (user_id,),
        ).fetchall()
    return [
        {**row, "starred": bool(row["starred"]), "sent_back": json.loads(row["sent_back"])} for row in map(dict, rows)
    ]


def load_paper(user_id: int, paper_id: str) -> dict[str, Any] | None:
    """The content, the reviews and the send-backs of one paper."""
    with _connect() as db:
        row = db.execute("SELECT content FROM papers WHERE id = ? AND user_id = ?", (paper_id, user_id)).fetchone()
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


def load_file(user_id: int, paper_id: str, name: str) -> tuple[bytes, str, str] | None:
    """(data, media type, topic of the paper) of one stored file."""
    with _connect() as db:
        row = db.execute(
            "SELECT data, topic FROM files JOIN papers ON papers.id = paper_id"
            " WHERE paper_id = ? AND user_id = ? AND name = ?",
            (paper_id, user_id, name),
        ).fetchone()
    return row and (row["data"], mimetypes.guess_type(name)[0] or "application/octet-stream", row["topic"])


def star_paper(user_id: int, paper_id: str, starred: bool) -> bool:
    """Set or clear the star; return whether the paper exists."""
    with _connect() as db:
        return (
            db.execute(
                "UPDATE papers SET starred = ? WHERE id = ? AND user_id = ?", (starred, paper_id, user_id)
            ).rowcount
            > 0
        )


def delete_paper(user_id: int, paper_id: str) -> bool:
    """Delete a paper with everything that belongs to it; return whether it existed."""
    with _connect() as db:
        return db.execute("DELETE FROM papers WHERE id = ? AND user_id = ?", (paper_id, user_id)).rowcount > 0
