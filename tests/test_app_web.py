import asyncio
import io
import json
import os
import re
import shutil
import sqlite3
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from agent_framework import AgentResponseUpdate, Content, FunctionalWorkflow, RunContext, step, workflow
from fastapi.routing import APIRoute
from PIL import Image

import app_web
from core import database
from core.database import User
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


def browser() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_web.app), base_url="http://test")


@asynccontextmanager
async def signed_in(name: str = "moyu") -> AsyncIterator[httpx.AsyncClient]:
    async with browser() as client:
        answer = await client.post("/api/register", json={"name": name, "password": "correct horse"})
        assert answer.status_code == 204
        yield client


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
        async with signed_in() as client:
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
        async with signed_in() as client:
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
        async with signed_in() as client:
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
        user = database.add_user("moyu", "correct horse")
        assert user
        run = app_web.Run("Cats", "abc", user.id, content=Paper(topic="Cats").to_dict())
        run.answers.put_nowait({"request_id": "r", "action": "redo", "section": "method", "feedback": "Shorter"})
        await app_web.drive(run, FailingPipeline(), Paper(topic="Cats"))  # type: ignore[arg-type]
        (listed,) = database.list_papers(user.id)
        assert "No luck" in listed["error"]
        assert (listed["score"], listed["sent_back"]) == (4, ["method"])

    asyncio.run(scenario())


def test_a_broken_library_does_not_lose_the_paper(backend: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("disk full")

    async def scenario() -> None:
        async with signed_in() as client:
            monkeypatch.setattr(database, "save_paper", broken)
            events, _ = await full_run(client)
            assert [name for name, _ in events][-2:] == ["log", "done"]

    asyncio.run(scenario())


def test_every_endpoint_needs_a_sign_in(backend: Path) -> None:
    open_paths = {"/", "/api/register", "/api/login", "/api/guest", "/api/logout"}

    async def scenario() -> None:
        async with browser() as client:
            client.cookies.set("session", "made-up")
            checked = 0
            for route in app_web.app.routes:
                if not isinstance(route, APIRoute) or route.path in open_paths:
                    continue
                url = route.path.replace("{note_id}", "1").replace("{name:path}", "cats.pdf")
                for method in route.methods or ():
                    checked += 1
                    assert (await client.request(method, url)).status_code == 401, (method, url)
            assert checked > 10

    asyncio.run(scenario())


def test_accounts(backend: Path) -> None:
    async def scenario() -> None:
        async with signed_in("Moyu") as client, browser() as other:
            assert (await client.get("/api/me")).json() == {"name": "Moyu", "guest": False}
            for name, password, status in (
                ("a", "long enough", 422),
                ("tim", "short", 422),
                ("MOYU", "long enough", 409),
            ):
                answer = await other.post("/api/register", json={"name": name, "password": password})
                assert answer.status_code == status
            async with signed_in("\u5c0f\u660e") as short:  # a Chinese name often has two characters
                assert (await short.get("/api/me")).json()["name"] == "\u5c0f\u660e"
            wrong = await other.post("/api/login", json={"name": "Moyu", "password": "wrong horse"})
            nobody = await other.post("/api/login", json={"name": "nobody", "password": "wrong horse"})
            assert (wrong.status_code, wrong.json()) == (nobody.status_code, nobody.json())
            assert (await other.get("/api/me")).status_code == 401

            right = await other.post("/api/login", json={"name": "moyu", "password": "correct horse"})
            assert "HttpOnly" in right.headers["set-cookie"]
            token = other.cookies["session"]
            assert (await other.post("/api/logout")).status_code == 204
            other.cookies.set("session", token)
            assert (await other.get("/api/me")).status_code == 401, "a token is worthless after signing out"
            assert (await client.get("/api/me")).status_code == 200, "the other browser stays signed in"

    asyncio.run(scenario())


def test_nobody_reaches_the_papers_of_another_account(backend: Path) -> None:
    async def scenario() -> None:
        async with signed_in("moyu") as owner, signed_in("tim") as other:
            _, paper_id = await full_run(owner)
            url = f"/api/library/{paper_id}"
            figure = f"/output/{paper_id}/figure_1.png"
            assert (await owner.get(figure)).content == PNG
            assert (await other.get("/api/library")).json() == []
            decision = {"request_id": "r", "action": "approve"}
            for answer in (
                await other.get(figure),
                await owner.get("/output/../papers.db"),
                await other.get(url),
                await other.get(f"{url}/files/figure_1.png"),
                await other.get(f"{url}/download?format=pdf"),
                await other.patch(url, json={"starred": True}),
                await other.delete(url),
                await other.get(f"/api/papers/{paper_id}/events"),
                await other.get(f"/api/papers/{paper_id}/download?format=pdf"),
                await other.post(f"/api/papers/{paper_id}/responses", json=decision),
            ):
                assert answer.status_code == 404
            assert (await owner.get(url)).status_code == 200

    asyncio.run(scenario())


def test_signing_out_stops_the_run_of_that_browser(backend: Path) -> None:
    async def scenario() -> None:
        async with signed_in("moyu") as owner, signed_in("tim") as other:
            started = await owner.post("/api/papers", data={"topic": "Cats"})
            assert started.status_code == 200
            await other.post("/api/logout")
            await other.post("/api/login", json={"name": "tim", "password": "correct horse"})
            assert (await other.post("/api/papers", data={"topic": "Dogs"})).status_code == 409
            await owner.post("/api/logout")
            await asyncio.sleep(0.05)
            events, _ = await full_run(other)
            assert events[-1][0] == "done"

    asyncio.run(scenario())


def test_chat_streams_tools_text_and_errors(backend: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeAssistant:
        def __init__(self, user: User) -> None:
            self.user = user

        async def run(self, text: str, *, stream: bool) -> AsyncIterator[AgentResponseUpdate]:
            for piece in ("{", "}"):  # the AI service sends one call in pieces, each with its name
                yield AgentResponseUpdate(contents=[Content.from_function_call("c", "list_my_papers", arguments=piece)])
            yield AgentResponseUpdate(contents=[Content.from_function_result("c", result=[])])
            for call_id, result in (("d", "Already stored"), ("e", "Stored")):  # only a real change is shown
                yield AgentResponseUpdate(contents=[Content.from_function_call(call_id, "remember")])
                yield AgentResponseUpdate(contents=[Content.from_function_result(call_id, result=result)])
            yield AgentResponseUpdate(contents=[Content.from_text(self.user.name, merge_mode="append")])
            yield AgentResponseUpdate(contents=[Content.from_text(self.user.name, merge_mode="replace")])
            if text == "fail":
                raise ValueError("No luck\nGenerate the paper again.")

    monkeypatch.setattr(app_web, "make_assistant", FakeAssistant)

    async def scenario() -> None:
        async with signed_in() as client:
            assert (await client.post("/api/chat", json={"text": " "})).status_code == 422
            lines = (await client.post("/api/chat", json={"text": "fail"})).text.splitlines()
            assert [json.loads(line) for line in lines] == [
                {"tool": "list_my_papers"},
                {"tool": "remember"},
                {"text": "moyu"},
                {"error": "No luck\nAsk again.", "detail": "No luck\nGenerate the paper again."},
            ]

    asyncio.run(scenario())


def test_a_guest_leaves_nothing_behind(backend: Path) -> None:
    async def scenario() -> None:
        async with signed_in("moyu") as owner, browser() as guest, browser() as other:
            await full_run(owner)
            for client in (guest, other):
                assert (await client.post("/api/guest")).status_code == 204
            assert (await guest.get("/api/me")).json()["guest"] is True
            assert (await guest.get("/api/library")).json() == []
            _, paper_id = await full_run(guest)
            user = database.find_session(guest.cookies["session"])
            assert user
            await guest.post("/api/logout")
            assert database.load_paper(user.id, paper_id) is None
            assert database.check_user(user.name, "") is None
            assert (await other.get("/api/me")).status_code == 200, "another guest stays"
            assert len((await owner.get("/api/library")).json()) == 1

    asyncio.run(scenario())


def test_a_guest_takes_the_files_in_output_along(backend: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    output = backend / "output"
    output.mkdir()
    monkeypatch.setattr(app_web, "find_pipeline", lambda: make_pipeline(output))

    async def scenario() -> None:
        async with signed_in("moyu") as owner, browser() as guest:
            _, kept = await full_run(owner)
            await owner.post("/api/logout")
            assert (output / kept / "figure_1.png").is_file(), "only a guest is deleted"
            for name in ("paper.docx", "paper.pdf"):
                (output / name).rename(output / f"my {name}")

            await guest.post("/api/guest")
            await full_run(guest)
            (output / "paper.pdf").write_text("a newer paper with the same name")
            os.utime(output / "paper.pdf", (1, 1))
            await guest.post("/api/logout")
            assert {path.name for path in output.iterdir()} == {kept, "my paper.docx", "my paper.pdf", "paper.pdf"}

            await guest.post("/api/guest")  # signs out while the outline waits for the advisor
            files = [("figure", ("cat.png", PNG, "image/png"))]
            stopped = (await guest.post("/api/papers", data={"topic": "Cats"}, files=files)).json()["id"]
            assert (output / stopped).is_dir()
            await guest.post("/api/logout")
            assert not (output / stopped).exists()
            await guest.post("/api/guest")
            assert (await guest.post("/api/papers", data={"topic": "Dogs"})).status_code == 200, "nothing blocks it"
            await guest.post("/api/logout")

    asyncio.run(scenario())


def test_a_guest_can_change_to_an_account(backend: Path) -> None:
    async def scenario() -> None:
        async with signed_in("moyu") as owner, browser() as guest:
            await full_run(owner)
            for url, name in (("/api/login", "moyu"), ("/api/register", "tim")):
                await guest.post("/api/guest")
                _, paper_id = await full_run(guest)
                user = database.find_session(guest.cookies["session"])
                assert user
                database.add_note(user.id, "Loves penguins")
                database.add_messages(user.id, [("user", "Hi")])
                wrong = await guest.post("/api/login", json={"name": "moyu", "password": "wrong horse"})
                assert wrong.status_code == 401
                assert (await guest.get("/api/me")).json()["guest"] is True, "a wrong password changes nothing"

                # a paper that still runs is stopped: the page of the account could not show it
                assert (await guest.post("/api/papers", data={"topic": "Dogs"})).status_code == 200
                answer = await guest.post(url, json={"name": name, "password": "correct horse"})
                assert answer.status_code == 204
                assert (await guest.get("/api/me")).json() == {"name": name, "guest": False}
                assert paper_id in [paper["id"] for paper in (await guest.get("/api/library")).json()]
                assert (await guest.get(f"/api/library/{paper_id}/download?format=pdf")).text == "pdf"
                chat = (await guest.get("/api/chat")).json()
                assert [note["text"] for note in chat["notes"]] == ["Loves penguins"]
                assert chat["messages"] == [{"role": "user", "text": "Hi"}]
                assert not (backend / "output" / paper_id).exists(), "the library has the files"
                guest.cookies.clear()
            assert len((await owner.get("/api/library")).json()) == 2

    asyncio.run(scenario())


def test_the_files_of_a_guest_go_after_a_day(backend: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        async with browser() as guest, browser() as other:
            await guest.post("/api/guest")
            _, paper_id = await full_run(guest)
            monkeypatch.setattr(app_web, "runs", {})  # the program was restarted
            now = time.time()
            monkeypatch.setattr(time, "time", lambda: now + database.GUEST_SECONDS + 1)
            assert (backend / "output" / paper_id).is_dir()
            await other.post("/api/guest")
            assert not (backend / "output" / paper_id).exists()
            assert database.outputs_without_user() == {}

    asyncio.run(scenario())


def test_a_new_version_is_not_hidden_by_the_browser_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("index.html", "assets/css/index.css", "assets/js/index.js"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(name), tmp_path / name)
    monkeypatch.setattr(app_web, "ROOT", tmp_path)

    async def addresses() -> list[str]:
        async with browser() as client:
            answer = await client.get("/")
            assert answer.headers["cache-control"] == "no-cache"
            found = re.findall(r'"(assets/[^"]+)"', answer.text)
            assert [(await client.get(f"/{url}")).status_code for url in found] == [200, 200]
            return found

    style, script = asyncio.run(addresses())
    os.utime(tmp_path / "assets/js/index.js", (1, 1))
    new_style, new_script = asyncio.run(addresses())
    assert style == new_style
    assert script != new_script
