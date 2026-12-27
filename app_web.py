"""Web backend: serves index.html and runs the paper pipeline for it (API contract in README)."""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal

import uvicorn
from agent_framework import FunctionalWorkflow
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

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
REPLACED = "This paper is not in the output folder\nNewer papers have replaced it.\nGenerate the paper again."
FIGURE_SUFFIXES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}


@dataclass
class Run:
    """One paper being generated: its event queue for the page and the advisor answers it waits for."""

    topic: str = ""
    events: asyncio.Queue[tuple[str, dict[str, Any]]] = field(default_factory=asyncio.Queue)
    answers: asyncio.Queue[dict[str, Any]] = field(default_factory=asyncio.Queue)
    pending: set[str] = field(default_factory=set)
    files: dict[str, str] = field(default_factory=dict)
    finished: bool = False

    def send(self, event: str, data: dict[str, Any]) -> None:
        self.events.put_nowait((event, data))


class Decision(BaseModel):
    request_id: str
    action: Literal["approve", "redo"]
    section: str | None = None
    feedback: str | None = None


runs: dict[str, Run] = {}


def find_pipeline() -> FunctionalWorkflow:
    return next(w for w in WORKFLOWS if isinstance(w, FunctionalWorkflow) and w.name == PIPELINE_NAME)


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
            stream = pipeline.run(responses=responses, stream=True)
        if not run.files:
            raise RuntimeError("The Word and PDF files were not made\nGenerate the paper again.")
        run.send("done", {})
    except Exception as error:
        logger.exception("The run failed")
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

    runs[paper_id] = run = Run(topic)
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
        raise HTTPException(404, REPLACED)
    return FileResponse(path, filename=topic_name(run.topic) + Path(path).suffix)  # without the number of output/


def saved_papers() -> dict[str, Path]:
    """The exported papers the output folder still holds, newest first: file name -> its JSON file."""
    files = [file for file in OUTPUT.glob("*.json") if file.with_suffix(".pdf").is_file()]
    return {file.stem: file for file in sorted(files, key=lambda file: file.stat().st_mtime, reverse=True)}


def saved_paper(name: str) -> Path:
    # Looked up in the list, never joined to a path, so a name cannot lead out of the folder.
    if (file := saved_papers().get(name)) is None:
        raise HTTPException(404, REPLACED)
    return file


@app.get("/api/history")
def history() -> list[dict[str, Any]]:
    papers = []
    for name, file in saved_papers().items():
        paper = json.loads(file.read_text(encoding="utf-8"))
        papers.append(
            {
                "id": name,
                "name": topic_name(paper["topic"]),
                "topic": paper["topic"],
                "title": paper["title"],
                "time": file.stat().st_mtime,
            }
        )
    return papers


@app.get("/api/history/{name}")
def history_paper(name: str) -> FileResponse:
    return FileResponse(saved_paper(name), media_type="application/json")


@app.get("/api/history/{name}/download")
def history_download(name: str, format: Literal["docx", "pdf"]) -> FileResponse:
    file = saved_paper(name)
    path = file.with_suffix(f".{format}")
    if not path.is_file():
        raise HTTPException(404, REPLACED)
    topic = json.loads(file.read_text(encoding="utf-8"))["topic"]
    return FileResponse(path, filename=topic_name(topic) + path.suffix)  # as in download()


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
