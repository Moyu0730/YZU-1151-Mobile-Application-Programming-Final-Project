"""Web backend: serves index.html and runs the paper pipeline for it (API contract in README)."""

import asyncio
import json
import logging
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

import uvicorn
from agent_framework import FunctionalWorkflow
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core import database
from core.errors import explain
from core.main_agent import ROOT
from core.paper import ABSURDITY, Figure, Paper
from core.progress import listener
from tools.exporter import topic_name
from tools.image_input import fit_upload
from workflows import WORKFLOWS

logger = logging.getLogger(__name__)

OUTPUT = ROOT / "output"
PIPELINE_NAME = "paper_pipeline"
MAX_TOPIC_LENGTH = 120  # same as the topic box in index.html
MAX_FIGURE_BYTES = 10 * 1024 * 1024
MAX_FIGURES = 5  # same as assets/js/index.js
FIGURE_SUFFIXES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}


@dataclass
class Run:
    """One paper being generated: its event queue for the page and the advisor answers it waits for."""

    topic: str = ""
    id: str = ""  # a run without one is not stored in the library
    content: dict[str, Any] = field(default_factory=dict)  # the latest Paper.to_dict()
    reviews: list[list[dict[str, Any]]] = field(default_factory=list)  # of every round
    send_backs: list[dict[str, Any]] = field(default_factory=list)
    events: asyncio.Queue[tuple[str, dict[str, Any]]] = field(default_factory=asyncio.Queue)
    answers: asyncio.Queue[dict[str, Any]] = field(default_factory=asyncio.Queue)
    pending: set[str] = field(default_factory=set)
    files: dict[str, str] = field(default_factory=dict)
    finished: bool = False

    def send(self, event: str, data: dict[str, Any]) -> None:
        if event == "paper":
            self.content = data
        self.events.put_nowait((event, data))


class Star(BaseModel):
    starred: bool


class Decision(BaseModel):
    request_id: str
    action: Literal["approve", "redo"]
    section: str | None = None
    feedback: str | None = None


runs: dict[str, Run] = {}


def find_pipeline() -> FunctionalWorkflow:
    return next(w for w in WORKFLOWS if isinstance(w, FunctionalWorkflow) and w.name == PIPELINE_NAME)


def figure_name(number: int, path: str) -> str:
    return f"figure_{number}{Path(path).suffix}"


async def store(run: Run, error: str | None = None) -> None:
    """Put a run that ended into the library; the paper itself is fine when that fails."""
    if not run.id:
        return
    paths = {f"paper.{kind}": Path(path) for kind, path in run.files.items()}
    for number, figure in enumerate(run.content["figures"], start=1):
        paths[figure_name(number, figure["path"])] = ROOT / figure["path"]

    def save() -> None:
        files = {name: path.read_bytes() for name, path in paths.items() if path.is_file()}
        database.save_paper(run.id, time.time(), run.content, run.reviews, run.send_backs, files, error)

    try:
        await asyncio.to_thread(save)
    except (sqlite3.Error, OSError):
        logger.exception("The library was not updated")
        run.send("log", {"message": "The paper could not be added to the Library"})


async def drive(run: Run, pipeline: FunctionalWorkflow, paper: Paper) -> None:
    """Run the pipeline, pausing at every advisor request until the page answers it."""
    listener.set(run.send)  # report() calls reach this run live; drive() is its own task, so it stays local
    try:
        stream = pipeline.run(paper, stream=True)
        while True:
            requests = 0
            async for event in stream:
                if event.type == "request_info" and event.request_id:
                    requests += 1
                    run.pending.add(event.request_id)
                    if event.data["kind"] == "review":
                        run.reviews.append(event.data["reviews"])
                    run.send("request", {"request_id": event.request_id, **event.data})
                elif event.type == "output":
                    docx, pdf = event.data
                    run.files = {"docx": str(docx), "pdf": str(pdf)}
            if not requests:
                break
            responses = {}
            for _ in range(requests):
                answer = await run.answers.get()
                responses[answer.pop("request_id")] = answer
                if answer["action"] == "redo":
                    run.send_backs.append({"section": answer["section"], "feedback": answer.get("feedback")})
            stream = pipeline.run(responses=responses, stream=True)
        if not run.files:
            raise RuntimeError("The Word and PDF files were not made\nGenerate the paper again.")
        await store(run)
        run.send("done", {})
    except Exception as error:
        logger.exception("The run failed")
        await store(run, explain(error))
        run.send("failed", {"message": explain(error), "detail": str(error) or type(error).__name__})
    except asyncio.CancelledError:  # not an Exception: without this the page would wait forever
        run.send(
            "failed",
            {"message": "The run was cancelled\nThe program was stopped.\nGenerate the paper again."},
        )
        raise
    finally:
        run.finished = True


def get_run(paper_id: str) -> Run:
    if paper_id not in runs:
        raise HTTPException(
            404, "This paper is no longer known\nThe program was probably restarted.\nGenerate the paper again."
        )
    return runs[paper_id]


app = FastAPI(title="BS Paper Generator")
OUTPUT.mkdir(exist_ok=True)
app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")
app.mount("/output", StaticFiles(directory=OUTPUT), name="output")
tasks: set[asyncio.Task[None]] = set()  # keeps running pipelines from being garbage-collected


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(ROOT / "index.html")


@app.post("/api/papers")
async def create_paper(
    topic: Annotated[str, Form()],
    figure: Annotated[list[UploadFile] | None, File()] = None,
    absurdity: Annotated[str, Form()] = "deadpan",
) -> dict[str, str]:
    topic = topic.strip()
    if not topic or len(topic) > MAX_TOPIC_LENGTH:
        raise HTTPException(422, f"The topic must be 1 to {MAX_TOPIC_LENGTH} characters")
    if absurdity not in ABSURDITY:
        raise HTTPException(422, f"The absurdity must be one of {', '.join(ABSURDITY)}")
    # shortcut: one paper at a time because WORKFLOWS holds one built pipeline; build one per paper if needed
    if any(not run.finished for run in runs.values()):
        raise HTTPException(409, "Another paper is still being generated\nWait until it is finished, then try again.")
    pipeline = find_pipeline()

    paper_id = uuid.uuid4().hex
    paper = Paper(topic=topic, absurdity=absurdity)
    uploads = [upload for upload in figure or [] if upload.filename]
    if len(uploads) > MAX_FIGURES:
        raise HTTPException(422, f"At most {MAX_FIGURES} figures can be uploaded")
    images: dict[Path, bytes] = {}  # written only after every figure is accepted
    for number, upload in enumerate(uploads, start=1):
        suffix = FIGURE_SUFFIXES.get(upload.content_type or "")
        if suffix is None:
            raise HTTPException(
                415,
                f"{upload.filename} is not a supported image\nRemove it, or save it as PNG, JPEG, GIF or WebP.",
            )
        data = await upload.read(MAX_FIGURE_BYTES + 1)
        if len(data) > MAX_FIGURE_BYTES:
            raise HTTPException(
                413, f"{upload.filename} is larger than 10 MB\nSave it in a smaller size, then add it again."
            )
        try:
            data = await asyncio.to_thread(fit_upload, data, upload.filename or "The image")
        except ValueError as error:
            raise HTTPException(415, str(error)) from error
        images[OUTPUT / paper_id / f"figure_{number}{suffix}"] = data
    for path, data in images.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        paper.figures.append(Figure(caption="", path=path.relative_to(ROOT).as_posix()))

    runs[paper_id] = run = Run(topic, paper_id, paper.to_dict())
    task = asyncio.create_task(drive(run, pipeline, paper))
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return {"id": paper_id, "name": topic_name(topic)}


@app.get("/api/papers/{paper_id}/events")
async def events(paper_id: str) -> StreamingResponse:
    run = get_run(paper_id)

    async def stream() -> AsyncIterator[str]:
        while True:
            name, data = await run.events.get()
            yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            if name in ("done", "failed"):
                return

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/api/papers/{paper_id}/responses")
async def respond(paper_id: str, decision: Decision) -> dict[str, bool]:
    run = get_run(paper_id)
    if decision.request_id not in run.pending:
        raise HTTPException(
            409,
            "This review is closed\nIt was answered already, or its run ended.\nGo on, or generate a new paper.",
        )
    run.pending.discard(decision.request_id)  # a second answer to the same request gets 409
    run.answers.put_nowait(decision.model_dump())
    return {"ok": True}


@app.get("/api/papers/{paper_id}/download")
def download(paper_id: str, format: Literal["docx", "pdf"]) -> FileResponse:
    run = get_run(paper_id)
    path = run.files.get(format)
    if path is None or not Path(path).is_file():
        raise HTTPException(
            404, "This paper is not in the output folder\nNewer papers have replaced it.\nDownload it from the Library."
        )
    return FileResponse(path, filename=topic_name(run.topic) + Path(path).suffix)  # without the number of output/


def missing_paper() -> HTTPException:
    return HTTPException(404, "This paper is not in the library\nIt was probably deleted.\nReload the page.")


@app.get("/api/library")
def library() -> list[dict[str, Any]]:
    return [{**paper, "file_name": topic_name(paper["topic"])} for paper in database.list_papers()]


@app.get("/api/library/{paper_id}")
def library_paper(paper_id: str) -> dict[str, Any]:
    if (found := database.load_paper(paper_id)) is None:
        raise missing_paper()
    for number, figure in enumerate(found["paper"]["figures"], start=1):  # output/ keeps only the latest papers
        figure["path"] = f"api/library/{paper_id}/files/{figure_name(number, figure['path'])}"
    return found


@app.get("/api/library/{paper_id}/files/{name}")
def library_file(paper_id: str, name: str) -> Response:
    if (found := database.load_file(paper_id, name)) is None:
        raise missing_paper()
    data, media_type, _ = found
    return Response(data, media_type=media_type)


@app.get("/api/library/{paper_id}/download")
def library_download(paper_id: str, format: Literal["docx", "pdf"]) -> Response:
    if (found := database.load_file(paper_id, f"paper.{format}")) is None:
        raise missing_paper()
    data, media_type, topic = found
    name = quote(f"{topic_name(topic)}.{format}")
    return Response(
        data, media_type=media_type, headers={"Content-Disposition": f"attachment; filename*=utf-8''{name}"}
    )


@app.patch("/api/library/{paper_id}")
def star(paper_id: str, change: Star) -> dict[str, bool]:
    if not database.star_paper(paper_id, change.starred):
        raise missing_paper()
    return {"ok": True}


@app.delete("/api/library/{paper_id}")
def delete(paper_id: str) -> dict[str, bool]:
    if not database.delete_paper(paper_id):
        raise missing_paper()
    return {"ok": True}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
