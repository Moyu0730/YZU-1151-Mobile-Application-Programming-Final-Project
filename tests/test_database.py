from pathlib import Path
from typing import Any

import pytest

from core import database
from core.paper import Paper


@pytest.fixture(autouse=True)
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(database, "PATH", tmp_path / "papers.db")
    return tmp_path / "papers.db"


def review(reviewer: str, score: int | None) -> dict[str, Any]:
    return {"reviewer": reviewer, "score": score, "verdict": "Fine", "text": "Text"}


def test_scores_come_from_the_last_round() -> None:
    rounds = [[review("strict", 1), review("savage", 2)], [review("strict", 8), review("savage", 5)]]
    send_backs: list[dict[str, Any]] = [
        {"section": "method", "feedback": None},
        {"section": "results", "feedback": "Shorter"},
    ]
    database.save_paper("a", 1, Paper(topic="Old").to_dict(), rounds, send_backs, {"paper.pdf": b"pdf"})
    database.save_paper("b", 2, Paper(topic="New", absurdity="odd").to_dict(), [], [], {}, "It broke")

    new, old = database.list_papers()
    assert (new["topic"], new["absurdity"], new["error"], new["score"], new["sent_back"]) == (
        "New", "odd", "It broke", None, [],
    )  # fmt: skip
    assert (old["topic"], old["error"], old["score"], old["sent_back"]) == ("Old", None, 6.5, ["method", "results"])
    found = database.load_paper("a")
    assert found
    assert [(item["round"], item["score"]) for item in found["reviews"]] == [(1, 1), (1, 2), (2, 8), (2, 5)]
    assert found["send_backs"] == [{"section": "method", "feedback": ""}, {"section": "results", "feedback": "Shorter"}]
    assert Paper.from_dict(found["paper"]) == Paper(topic="Old")


def test_deleting_a_paper_deletes_its_files(library: Path) -> None:
    content = Paper(topic="Cats").to_dict()
    database.save_paper("a", 1, content, [[review("strict", 3)]], [], {"paper.pdf": bytes(500_000)})
    database.save_paper("b", 2, content, [], [], {"paper.pdf": b"kept"})
    size = library.stat().st_size
    assert database.delete_paper("a")
    assert library.stat().st_size < size - 400_000, "the file gets smaller again"
    assert database.load_file("a", "paper.pdf") is None
    assert database.load_file("b", "paper.pdf") == (b"kept", "application/pdf", "Cats")
    assert not database.delete_paper("a")
