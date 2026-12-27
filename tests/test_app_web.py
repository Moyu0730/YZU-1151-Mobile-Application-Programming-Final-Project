import asyncio
import io
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from agent_framework import FunctionalWorkflow, RunContext, step, workflow
from PIL import Image

import app_web
from core import database
from core.paper import Paper
from core.progress import report


def image_bytes(kind: str) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", (8, 8)).save(data, kind)
    return data.getvalue()


PNG, JPEG = image_bytes("PNG"), image_bytes("JPEG")


def make_pipeline(out_dir: Path) -> FunctionalWorkflow:
    @step
    async def write_outline(paper: Paper, ctx: RunContext) -> str:
        await report(ctx, "agent", {"agent": "outline", "state": "running"})
        return f"Outline of {paper.topic}"

    @step
    async def export(outline: str, ctx: RunContext) -> tuple[str, str]:
        await report(ctx, "log", {"message": "exporting"})
        docx, pdf = out_dir / "paper.docx", out_dir / "paper.pdf"
        docx.write_text("docx")
        pdf.write_text("pdf")
        return str(docx), str(pdf)

    @workflow(name="paper_pipeline")
    async def pipeline(paper: Paper, ctx: RunContext) -> tuple[str, str]:
        outline = await write_outline(paper)
        answer = await ctx.request_info({"kind": "outline", "reviews": []}, dict)
        assert answer["action"] == "approve"
        return await export(outline)

    return pipeline.build()


@pytest.fixture
def backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(app_web, "ROOT", tmp_path)
    monkeypatch.setattr(app_web, "OUTPUT", tmp_path / "output")
    monkeypatch.setattr(app_web, "runs", {})
    monkeypatch.setattr(database, "PATH", tmp_path / "papers.db")
    monkeypatch.setattr(app_web, "find_pipeline", lambda: make_pipeline(tmp_path))
    return tmp_path


def parse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in body.strip().split("\n\n"):
        name, data = block.split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


async def full_run(client: httpx.AsyncClient) -> tuple[list[tuple[str, dict[str, Any]]], str]:
    files = [("figure", ("cat.png", PNG, "image/png")), ("figure", ("dog.jpg", JPEG, "image/jpeg"))]
    paper_id = (await client.post("/api/papers", data={"topic": "Cats"}, files=files)).json()["id"]
    listening = asyncio.create_task(client.get(f"/api/papers/{paper_id}/events"))
    run = app_web.runs[paper_id]
    for _ in range(500):  # the pipeline pauses for the advisor within a few milliseconds
        if run.pending:
            break
        await asyncio.sleep(0.01)
    decision = {"request_id": next(iter(run.pending)), "action": "approve"}
    answer = await client.post(f"/api/papers/{paper_id}/responses", json=decision)
    assert answer.status_code == 200
    again = await client.post(f"/api/papers/{paper_id}/responses", json=decision)
    assert again.status_code == 409
    return parse((await listening).text), paper_id


def test_full_run_streams_events_and_serves_files(backend: Path) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=app_web.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            events, paper_id = await full_run(client)
            assert [name for name, _ in events] == ["agent", "request", "log", "done"]
            assert events[1][1]["kind"] == "outline"
            download = await client.get(f"/api/papers/{paper_id}/download", params={"format": "pdf"})
            assert download.text == "pdf"
            assert download.headers["content-disposition"] == 'attachment; filename="Cats.pdf"'
        assert (backend / "output" / paper_id / "figure_1.png").read_bytes() == PNG
        assert (backend / "output" / paper_id / "figure_2.jpg").read_bytes() == JPEG

    asyncio.run(scenario())


def test_rejects_bad_requests(backend: Path) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=app_web.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.post("/api/papers", data={"topic": "  "})).status_code == 422
            answer = await client.post("/api/papers", data={"topic": "x", "absurdity": "very"})
            assert answer.status_code == 422
            image, text = ("figure", ("a.png", PNG, "image/png")), ("figure", ("a.txt", b"hi", "text/plain"))
            large = ("figure", ("b.png", b"b" * (app_web.MAX_FIGURE_BYTES + 1), "image/png"))
            for files, status in (([image, text], 415), ([image, large], 413), ([image] * 6, 422)):
                answer = await client.post("/api/papers", data={"topic": "x"}, files=files)
                assert answer.status_code == status
            broken = [("figure", ("my cat.png", b"a", "image/png"))]
            answer = await client.post("/api/papers", data={"topic": "x"}, files=broken)
            assert answer.status_code == 415
            assert answer.json()["detail"].startswith("my cat.png cannot be opened\n")
            assert not list((backend / "output").glob("*/*")), "a refused upload leaves no files"
            assert (await client.get("/api/papers/nope/events")).status_code == 404

    asyncio.run(scenario())


def test_cancelled_run_tells_the_page() -> None:
    class CancelledPipeline:
        def run(self, *_: object, **__: object) -> Any:
            async def stream() -> Any:
                raise asyncio.CancelledError
                yield

            return stream()

    run = app_web.Run()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(app_web.drive(run, CancelledPipeline(), Paper(topic="x")))  # type: ignore[arg-type]
    assert run.events.get_nowait() == (
        "failed",
        {"message": "The run was cancelled\nThe program was stopped.\nGenerate the paper again."},
    )
    assert run.finished


def test_library_keeps_a_finished_run(backend: Path) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=app_web.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            _, paper_id = await full_run(client)
            url = f"/api/library/{paper_id}"
            (listed,) = (await client.get("/api/library")).json()
            assert (listed["id"], listed["topic"], listed["error"], listed["starred"]) == (
                paper_id,
                "Cats",
                None,
                False,
            )

            shutil.rmtree(backend / "output")  # the library does not need the folder
            figures = (await client.get(url)).json()["paper"]["figures"]
            assert [figure["path"] for figure in figures] == [
                f"api/library/{paper_id}/files/figure_1.png",
                f"api/library/{paper_id}/files/figure_2.jpg",
            ]
            image = await client.get(f"/{figures[1]['path']}")
            assert (image.content, image.headers["content-type"]) == (JPEG, "image/jpeg")
            download = await client.get(f"{url}/download", params={"format": "pdf"})
            assert download.text == "pdf"
            assert download.headers["content-disposition"] == "attachment; filename*=utf-8''Cats.pdf"

            assert (await client.patch(url, json={"starred": True})).status_code == 200
            assert (await client.get("/api/library")).json()[0]["starred"]
            assert (await client.delete(url)).status_code == 200
            assert (await client.get("/api/library")).json() == []
            for answer in (
                await client.get(url),
                await client.get(f"{url}/files/figure_1.png"),
                await client.get(f"{url}/download?format=pdf"),
                await client.patch(url, json={"starred": True}),
                await client.delete(url),
            ):
                assert answer.status_code == 404

    asyncio.run(scenario())


def test_library_keeps_reviews_send_backs_and_failures(backend: Path) -> None:
    class FailingPipeline:
        def run(self, *_: object, responses: dict[str, Any] | None = None, **__: object) -> Any:
            async def stream() -> Any:
                if responses:
                    raise ValueError("No luck")
                review = {"reviewer": "strict", "score": 4, "verdict": "No", "text": "Bad"}
                yield SimpleNamespace(type="request_info", request_id="r", data={"kind": "review", "reviews": [review]})

            return stream()

    async def scenario() -> None:
        run = app_web.Run("Cats", "abc", Paper(topic="Cats").to_dict())
        run.answers.put_nowait({"request_id": "r", "action": "redo", "section": "method", "feedback": "Shorter"})
        await app_web.drive(run, FailingPipeline(), Paper(topic="Cats"))  # type: ignore[arg-type]
        (listed,) = database.list_papers()
        assert "No luck" in listed["error"]
        assert (listed["score"], listed["sent_back"]) == (4, ["method"])

    asyncio.run(scenario())


def test_a_broken_library_does_not_lose_the_paper(backend: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(database, "PATH", backend / "missing" / "papers.db")

    async def scenario() -> None:
        transport = httpx.ASGITransport(app=app_web.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            events, _ = await full_run(client)
            assert [name for name, _ in events][-2:] == ["log", "done"]

    asyncio.run(scenario())
