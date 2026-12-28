import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from core import database
from core.paper import Paper


@pytest.fixture(autouse=True)
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(database, "PATH", tmp_path / "papers.db")
    database.add_user("moyu", "correct horse")
    return tmp_path / "papers.db"


USER = 1  # the first account


def review(reviewer: str, score: int | None) -> dict[str, Any]:
    return {"reviewer": reviewer, "score": score, "verdict": "Fine", "text": "Text"}


def test_scores_come_from_the_last_round() -> None:
    rounds = [[review("strict", 1), review("savage", 2)], [review("strict", 8), review("savage", 5)]]
    send_backs: list[dict[str, Any]] = [
        {"section": "method", "feedback": None},
        {"section": "results", "feedback": "Shorter"},
    ]
    database.save_paper(USER, "a", 1, Paper(topic="Old").to_dict(), rounds, send_backs, {"paper.pdf": b"pdf"})
    database.save_paper(USER, "b", 2, Paper(topic="New", absurdity="odd").to_dict(), [], [], {}, "It broke")

    new, old = database.list_papers(USER)
    assert (new["topic"], new["absurdity"], new["error"], new["score"], new["sent_back"]) == (
        "New", "odd", "It broke", None, [],
    )  # fmt: skip
    assert (old["topic"], old["error"], old["score"], old["sent_back"]) == ("Old", None, 6.5, ["method", "results"])
    found = database.load_paper(USER, "a")
    assert found
    assert [(item["round"], item["score"]) for item in found["reviews"]] == [(1, 1), (1, 2), (2, 8), (2, 5)]
    assert found["send_backs"] == [{"section": "method", "feedback": ""}, {"section": "results", "feedback": "Shorter"}]
    assert Paper.from_dict(found["paper"]) == Paper(topic="Old")


def test_deleting_a_paper_deletes_its_files(library: Path) -> None:
    content = Paper(topic="Cats").to_dict()
    database.save_paper(USER, "a", 1, content, [[review("strict", 3)]], [], {"paper.pdf": bytes(500_000)})
    database.save_paper(USER, "b", 2, content, [], [], {"paper.pdf": b"kept"})
    size = library.stat().st_size
    assert database.delete_paper(USER, "a")
    assert library.stat().st_size < size - 400_000, "the file gets smaller again"
    assert database.load_file(USER, "a", "paper.pdf") is None
    assert database.load_file(USER, "b", "paper.pdf") == (b"kept", "application/pdf", "Cats")
    assert not database.delete_paper(USER, "a")


def test_a_library_from_before_accounts_goes_to_the_first_one(library: Path) -> None:
    library.unlink()
    with closing(sqlite3.connect(library)) as db, db:
        db.execute(
            "CREATE TABLE papers (id TEXT PRIMARY KEY, topic TEXT NOT NULL, title TEXT NOT NULL,"
            " absurdity TEXT NOT NULL, created REAL NOT NULL, error TEXT, "
            "starred INTEGER NOT NULL DEFAULT 0, content TEXT NOT NULL)"
        )
        db.execute("INSERT INTO papers VALUES ('a', 'Cats', 'T', 'odd', 1, NULL, 1, '{}')")
    guest = database.find_session(guest_token := database.open_guest_session())
    assert guest
    assert database.list_papers(guest.id) == [], "a guest does not take the papers without an owner"
    database.save_paper(guest.id, "g", 1, Paper(topic="Dogs").to_dict(), [], [], {"paper.pdf": b"pdf"})
    database.close_session(guest_token)
    assert database.load_file(guest.id, "g", "paper.pdf") is None
    first, second = database.add_user("moyu", "correct horse"), database.add_user("tim", "correct horse")
    assert first
    assert second
    (paper,) = database.list_papers(first.id)
    assert (paper["topic"], paper["starred"]) == ("Cats", True)
    assert database.list_papers(second.id) == []


def test_a_session_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    user = database.check_user("moyu", "correct horse")
    assert user
    token = database.open_session(user)
    assert database.find_session(token) == user
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + database.SESSION_SECONDS + 1)
    assert database.find_session(token) is None


def test_secrets_are_stored_as_hashes(library: Path) -> None:
    user = database.check_user("moyu", "correct horse")
    assert user
    token = database.open_session(user)
    data = library.read_bytes()
    assert b"correct horse" not in data
    assert token.encode() not in data


def test_a_guest_ends_after_a_day(monkeypatch: pytest.MonkeyPatch) -> None:
    guest = database.find_session(database.open_guest_session())
    user = database.check_user("moyu", "correct horse")
    assert guest
    assert guest.guest
    assert user
    database.add_note(guest.id, "Loves penguins")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + database.GUEST_SECONDS + 1)
    database.open_session(user)
    assert database.list_notes(guest.id) == []
