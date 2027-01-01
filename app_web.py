"""Web backend: serves index.html and runs the paper pipeline for it (API contract in README)."""

import asyncio
import json
import logging
import re
import shutil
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
from fastapi import Cookie, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core import database
from core.assistant import DELETED, STORED, make_assistant
from core.database import User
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
MAX_PASSWORD_LENGTH = 128
MAX_QUESTION_LENGTH = 2000  # same as the chat box in index.html
MAX_FIGURE_BYTES = 10 * 1024 * 1024
MAX_FIGURES = 5  # same as assets/js/index.js
FIGURE_SUFFIXES = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}


@dataclass
class Run:
    """One paper being generated: its event queue for the page and the advisor answers it waits for."""

    topic: str = ""
    id: str = ""  # a run without one is not stored in the library
    user_id: int = 0
    guest: bool = False
    session: str = ""  # the token of the sign-in that started it; signing out stops the run
    task: asyncio.Task[None] | None = None  # also keeps the running pipeline from being garbage-collected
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


class Credentials(BaseModel):
    name: str
    password: str


class Question(BaseModel):
    text: str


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
        database.save_paper(run.user_id, run.id, time.time(), run.content, run.reviews, run.send_backs, files, error)

    try:
        await asyncio.to_thread(save)
    except (sqlite3.Error, OSError):
        logger.exception("The library was not updated")
        run.send("log", {"message": "The paper could not be added to the Library"})


def remember_files(run: Run) -> None:
    """Note what a guest's run left in output/, so it can be deleted with the guest, even after a restart."""
    paths = [OUTPUT / run.id, *(ROOT / figure["path"] for figure in run.content["figures"])]
    paths += [ROOT / path for path in run.files.values()]
    database.add_outputs(run.user_id, {str(path): path.stat().st_mtime_ns for path in paths if path.exists()})


def delete_guest_files() -> None:
    """Delete what the guests that are gone left in output/. A file open in Word is tried again next time."""
    for name, modified in database.outputs_without_user().items():
        path = Path(name)
        try:
            if path.is_dir():
                shutil.rmtree(path)
            elif path.is_file() and path.stat().st_mtime_ns == modified:  # else edited by the user, or a newer paper
                path.unlink()
        except OSError:
            logger.warning("%s cannot be deleted yet", path)
        else:
            database.forget_output(name)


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
        if run.guest:
            remember_files(run)


def get_run(paper_id: str, user: User) -> Run:
    if paper_id not in runs or runs[paper_id].user_id != user.id:
        raise HTTPException(
            404, "This paper is no longer known\nThe program was probably restarted.\nGenerate the paper again."
        )
    return runs[paper_id]


app = FastAPI(title="BS Paper Generator")
OUTPUT.mkdir(exist_ok=True)
app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def index() -> HTMLResponse:
    """The page, with the version of its styles and script in their addresses: the browser never mixes two versions."""
    page = (ROOT / "index.html").read_text(encoding="utf-8")
    for path in ("assets/css/index.css", "assets/js/index.js"):
        page = page.replace(path, f"{path}?v={(ROOT / path).stat().st_mtime_ns}")
    return HTMLResponse(page, headers={"Cache-Control": "no-cache"})


def signed_in(session: Annotated[str, Cookie()] = "") -> User:
    if (user := database.find_session(session)) is None:
        raise HTTPException(401, "You are signed out\nThe sign-in has ended.\nSign in again.")
    return user


SignedIn = Annotated[User, Depends(signed_in)]  # every endpoint but the page and the sign-in itself takes one


SessionToken = Annotated[str, Cookie(alias="session")]


def give_cookie(token: str, seconds: int) -> Response:
    delete_guest_files()  # of guests whose day is over, or who have an account now
    response = Response(status_code=204)
    # No "secure": the page is served over plain http, to this computer only.
    response.set_cookie("session", token, max_age=seconds, httponly=True, samesite="strict")
    return response


async def start_session(user: User, old_token: str) -> Response:
    old = await asyncio.to_thread(database.find_session, old_token)
    if old and old.guest:
        await stop_runs(old_token)
    token = await asyncio.to_thread(database.open_session, user, old_token)
    return await asyncio.to_thread(give_cookie, token, database.SESSION_SECONDS)


async def stop_runs(token: str) -> None:
    """Stop the running paper of a sign-in that ends: nobody could answer its reviews, and it blocks the next one."""
    stopped = [run for run in runs.values() if token and run.session == token and not run.finished]
    running = [run.task for run in stopped if run.task]
    for task in running:
        task.cancel()
    await asyncio.gather(*running, return_exceptions=True)
    for run in stopped:  # a task that is cancelled before its first step never reaches the end of drive()
        run.finished = True
        if run.guest:
            await asyncio.to_thread(remember_files, run)


@app.post("/api/register", status_code=204)
async def register(credentials: Credentials, session: SessionToken = "") -> Response:
    if not re.fullmatch(r"[\w.-]{2,20}", credentials.name):
        raise HTTPException(422, "The name must be 2 to 20 letters, digits, dots, hyphens or underscores")
    if not 8 <= len(credentials.password) <= MAX_PASSWORD_LENGTH:
        raise HTTPException(422, f"The password must be 8 to {MAX_PASSWORD_LENGTH} characters")
    user = await asyncio.to_thread(database.add_user, credentials.name, credentials.password)
    if user is None:
        raise HTTPException(409, "This name is taken. Choose another one, or sign in.")
    return await start_session(user, session)


# shortcut: no limit on wrong passwords, add one when the server listens on more than 127.0.0.1
@app.post("/api/login", status_code=204)
async def login(credentials: Credentials, session: SessionToken = "") -> Response:
    user = await asyncio.to_thread(database.check_user, credentials.name, credentials.password)
    if user is None:
        raise HTTPException(401, "The name or the password is wrong")
    return await start_session(user, session)


@app.post("/api/guest", status_code=204)
def guest() -> Response:
    return give_cookie(database.open_guest_session(), database.GUEST_SECONDS)


@app.post("/api/logout", status_code=204)
async def logout(session: SessionToken = "") -> Response:
    await stop_runs(session)
    await asyncio.to_thread(database.close_session, session)
    await asyncio.to_thread(delete_guest_files)
    response = Response(status_code=204)
    response.delete_cookie("session")
    return response


@app.get("/api/me")
def me(user: SignedIn) -> dict[str, str | bool]:
    return {"name": user.name, "guest": user.guest}


@app.get("/output/{name:path}")
def output_file(name: str, user: SignedIn) -> FileResponse:
    """A figure of a paper this user generates; nothing else in the folder can be read."""
    path = f"output/{name}"
    figures = {figure["path"] for run in runs.values() if run.user_id == user.id for figure in run.content["figures"]}
    if path not in figures or not (ROOT / path).is_file():
        raise HTTPException(404, "This figure does not exist")
    return FileResponse(ROOT / path)


@app.post("/api/papers")
async def create_paper(
    user: SignedIn,
    topic: Annotated[str, Form()],
    figure: Annotated[list[UploadFile] | None, File()] = None,
    absurdity: Annotated[str, Form()] = "deadpan",
    session: Annotated[str, Cookie()] = "",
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

    runs[paper_id] = run = Run(topic, paper_id, user.id, user.guest, session, content=paper.to_dict())
    run.task = asyncio.create_task(drive(run, pipeline, paper))
    return {"id": paper_id, "name": topic_name(topic)}


@app.get("/api/papers/{paper_id}/events")
async def events(paper_id: str, user: SignedIn) -> StreamingResponse:
    run = get_run(paper_id, user)

    async def stream() -> AsyncIterator[str]:
        while True:
            name, data = await run.events.get()
            yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            if name in ("done", "failed"):
                return

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/api/papers/{paper_id}/responses")
async def respond(paper_id: str, decision: Decision, user: SignedIn) -> dict[str, bool]:
    run = get_run(paper_id, user)
    if decision.request_id not in run.pending:
        raise HTTPException(
            409,
            "This review is closed\nIt was answered already, or its run ended.\nGo on, or generate a new paper.",
        )
    run.pending.discard(decision.request_id)  # a second answer to the same request gets 409
    run.answers.put_nowait(decision.model_dump())
    return {"ok": True}


@app.get("/api/papers/{paper_id}/download")
def download(paper_id: str, format: Literal["docx", "pdf"], user: SignedIn) -> FileResponse:
    run = get_run(paper_id, user)
    path = run.files.get(format)
    if path is None or not Path(path).is_file():
        raise HTTPException(
            404, "This paper is not in the output folder\nNewer papers have replaced it.\nDownload it from the Library."
        )
    return FileResponse(path, filename=topic_name(run.topic) + Path(path).suffix)  # without the number of output/


def missing_paper() -> HTTPException:
    return HTTPException(404, "This paper is not in the library\nIt was probably deleted.\nReload the page.")


@app.get("/api/library")
def library(user: SignedIn) -> list[dict[str, Any]]:
    return [{**paper, "file_name": topic_name(paper["topic"])} for paper in database.list_papers(user.id)]


@app.get("/api/library/{paper_id}")
def library_paper(paper_id: str, user: SignedIn) -> dict[str, Any]:
    if (found := database.load_paper(user.id, paper_id)) is None:
        raise missing_paper()
    for number, figure in enumerate(found["paper"]["figures"], start=1):  # output/ keeps only the latest papers
        figure["path"] = f"api/library/{paper_id}/files/{figure_name(number, figure['path'])}"
    return found


@app.get("/api/library/{paper_id}/files/{name}")
def library_file(paper_id: str, name: str, user: SignedIn) -> Response:
    if (found := database.load_file(user.id, paper_id, name)) is None:
        raise missing_paper()
    data, media_type, _ = found
    return Response(data, media_type=media_type)


@app.get("/api/library/{paper_id}/download")
def library_download(paper_id: str, format: Literal["docx", "pdf"], user: SignedIn) -> Response:
    if (found := database.load_file(user.id, paper_id, f"paper.{format}")) is None:
        raise missing_paper()
    data, media_type, topic = found
    name = quote(f"{topic_name(topic)}.{format}")
    return Response(
        data, media_type=media_type, headers={"Content-Disposition": f"attachment; filename*=utf-8''{name}"}
    )


@app.patch("/api/library/{paper_id}")
def star(paper_id: str, change: Star, user: SignedIn) -> dict[str, bool]:
    if not database.star_paper(user.id, paper_id, change.starred):
        raise missing_paper()
    return {"ok": True}


@app.delete("/api/library/{paper_id}")
def delete(paper_id: str, user: SignedIn) -> dict[str, bool]:
    if not database.delete_paper(user.id, paper_id):
        raise missing_paper()
    return {"ok": True}


@app.get("/api/chat")
def chat(user: SignedIn) -> dict[str, Any]:
    return {"messages": database.list_messages(user.id), "notes": database.list_notes(user.id)}


@app.post("/api/chat")
async def ask(question: Question, user: SignedIn) -> StreamingResponse:
    """Stream the answer as one JSON object per line: {"tool"}, {"text"} pieces, or {"error", "detail"}."""
    text = question.text.strip()
    if not text or len(text) > MAX_QUESTION_LENGTH:
        raise HTTPException(422, f"The message must be 1 to {MAX_QUESTION_LENGTH} characters")

    async def stream() -> AsyncIterator[str]:
        names: dict[str | None, str] = {}  # a call arrives in many pieces, and its result later
        try:
            async for update in make_assistant(user).run(text, stream=True):
                for content in update.contents:
                    if content.type == "function_call" and content.name:
                        names[content.call_id] = content.name
                    elif content.type == "function_result" and content.call_id in names:
                        name = names[content.call_id]
                        if name not in ("remember", "forget") or content.result in (STORED, DELETED):
                            yield json.dumps({"tool": name}) + "\n"
                    elif content.type == "text" and content.text and content.merge_mode != "replace":
                        yield json.dumps({"text": content.text}) + "\n"
        except Exception as error:
            logger.exception("The assistant failed")
            message = explain(error)
            for verb, ask_verb in (("generate", "ask"), ("Generate", "Ask")):
                message = message.replace(f"{verb} the paper again", f"{ask_verb} again")
            yield json.dumps({"error": message, "detail": str(error)}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache"})


@app.delete("/api/chat")
def clear_chat(user: SignedIn) -> dict[str, bool]:
    database.clear_messages(user.id)
    return {"ok": True}


@app.delete("/api/notes/{note_id}")
def delete_note(note_id: int, user: SignedIn) -> dict[str, bool]:
    if not database.delete_note(user.id, note_id):
        raise HTTPException(404, "This note was already deleted\nReload the page.")
    return {"ok": True}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)
