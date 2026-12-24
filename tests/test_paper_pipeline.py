import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

from app_web import Run, drive, find_pipeline
from core.paper import SECTIONS, Figure, Paper


@pytest.mark.parametrize("revise", [False, True])
@pytest.mark.parametrize("errors", [[], ["Missing references"]])
def test_paper_pipeline(monkeypatch: pytest.MonkeyPatch, revise: bool, errors: list[str]) -> None:
    calls: list[str] = []
    exported: list[Paper] = []

    class FakeAgent:
        def __init__(self, name: str) -> None:
            self.name = name

        async def run(self, prompt: str) -> SimpleNamespace:
            calls.append(self.name)
            data, _, feedback = prompt.split("Paper: ", 1)[1].partition(
                "\nRevise the existing section using this advisor feedback: "
            )
            paper = Paper.from_dict(json.loads(data))
            assert paper.figures == [Figure("", "output/cloud.png")]
            if self.name == "title":
                return SimpleNamespace(text=f"Study of {paper.topic}")
            if self.name == "outline":
                assert paper.title == "Study of Clouds"
                return SimpleNamespace(text=f"Outline {feedback}".strip())
            assert paper.outline == ("Outline Add a survey" if revise else "Outline")
            if self.name in SECTIONS:
                return SimpleNamespace(text=f"{self.name} {feedback}".strip())
            assert paper.conclusion == "conclusion"
            return SimpleNamespace(text=f"Revise\n{self.name} on {paper.method}")

    def check_paper(paper: Paper) -> list[str]:
        calls.append("checker")
        assert paper.method == ("method Explain the sample" if revise else "method")
        return errors

    def export_paper(paper: Paper) -> tuple[str, str]:
        calls.append("exporter")
        exported.append(paper)
        return "output/paper.docx", "output/paper.pdf"

    names = ("strict", "savage", "off_topic")
    agents = SimpleNamespace(
        WRITERS={name: FakeAgent(name) for name in SECTIONS},
        REVIEWERS=[FakeAgent(name) for name in names],
    )
    monkeypatch.setitem(sys.modules, "paper_agents", agents)
    monkeypatch.setitem(sys.modules, "tools.checker", SimpleNamespace(check_paper=check_paper))
    monkeypatch.setitem(sys.modules, "tools.exporter", SimpleNamespace(export_paper=export_paper))

    async def run() -> None:
        pipeline = find_pipeline()
        assert pipeline is not None
        backend = Run()
        paper = Paper(topic="Clouds", figures=[Figure("", "output/cloud.png")])
        task = asyncio.create_task(drive(backend, pipeline, paper))
        events = []
        requests: list[str] = []
        async with asyncio.timeout(5):
            while True:
                event, data = await backend.events.get()
                events.append((event, data))
                if event in ("done", "failed"):
                    break
                if event != "request":
                    continue
                assert not exported
                assert "checker" not in calls
                kind = data["kind"]
                requests.append(kind)
                answer = {"request_id": data["request_id"], "action": "approve"}
                if kind == "review":
                    method = "method Explain the sample" if requests.count("review") == 2 else "method"
                    assert data["reviews"] == [
                        {"reviewer": name, "verdict": "Revise", "text": f"{name} on {method}"} for name in names
                    ]
                if revise and requests.count(kind) == 1:
                    section, feedback = (
                        ("outline", "Add a survey") if kind == "outline" else ("method", "Explain the sample")
                    )
                    answer.update(action="redo", section=section, feedback=feedback)
                await backend.answers.put(answer)
            await task

        assert requests == (["outline", "outline", "review", "review"] if revise else ["outline", "review"])
        assert [data["stage"] for event, data in events if event == "stage" and data["state"] == "done"] == [
            "outline",
            "writing",
            "review",
            *([] if errors else ["export"]),
        ]
        assert [data for event, data in events if event == "checks"] == [
            {"checks": [{"label": errors[0] if errors else "Paper format", "ok": not errors}]}
        ]
        for name in (*SECTIONS, *names):
            assert calls.count(name) == 1 + int(revise and name in ("outline", "method", *names))
        assert calls.count("checker") == 1
        if errors:
            assert events[-1] == ("failed", {"message": errors[0]})
            assert not exported
            assert not backend.files
        else:
            assert events[-1] == ("done", {})
            assert backend.files == {"docx": "output/paper.docx", "pdf": "output/paper.pdf"}
            assert len(exported) == 1
            assert exported[0].retries == ({"outline": 1, "method": 1} if revise else {})
            assert exported[0].reviews == {name: f"{name} on {exported[0].method}" for name in names}

    asyncio.run(run())
