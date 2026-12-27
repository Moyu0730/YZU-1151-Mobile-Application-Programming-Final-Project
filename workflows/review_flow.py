"""Review a draft in parallel and revise the section selected by the advisor."""

import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any, TypedDict

from agent_framework import RunContext, step

from core.paper import BODY_SECTIONS, MAX_RETRY, Paper
from core.progress import report
from tools.citation import number_citations

REVIEWER_NAMES = ("strict", "savage", "off_topic")
REVISABLE_SECTIONS = (*BODY_SECTIONS, "abstract")
Reviewer = Callable[[str, Paper], Awaitable[tuple[int | None, str, str]]]
RevisionWriter = Callable[[str, Paper, str], Awaitable[str]]


class Review(TypedDict):
    reviewer: str
    score: int | None  # 1 to 10
    verdict: str
    text: str


@step(replay_key=lambda round_number, name, paper, reviewer: f"{round_number}-{name}")
async def review_paper(round_number: int, name: str, paper: Paper, reviewer: Reviewer, ctx: RunContext) -> Review:
    await report(ctx, "agent", {"agent": name, "state": "running"})
    score, verdict, text = await reviewer(name, paper)
    await report(ctx, "agent", {"agent": name, "state": "done"})
    return {"reviewer": name, "score": score, "verdict": verdict, "text": text}


@step(replay_key=lambda round_number, state: f"{round_number}-{state}")
async def report_stage(round_number: int, state: str, ctx: RunContext) -> None:
    await report(ctx, "stage", {"stage": "review", "state": state})


@step(replay_key=lambda round_number, paper: str(round_number))
async def show_for_review(round_number: int, paper: Paper, ctx: RunContext) -> None:
    await report(ctx, "paper", paper.to_dict())
    await report(ctx, "stage", {"stage": "review", "state": "review"})


@step(replay_key=lambda round_number, reviews: str(round_number))
async def ask_advisor(round_number: int, reviews: list[Review], ctx: RunContext) -> dict[str, Any]:
    # The backend supplies only the latest answer when the workflow resumes.
    answer: dict[str, Any] = await ctx.request_info(
        {"kind": "review", "reviews": reviews}, dict, request_id=f"review-{round_number}"
    )
    return answer


@step(replay_key=lambda section, attempt, paper, writer, feedback: f"{section}-{attempt}")
async def rewrite_section(
    section: str, attempt: int, paper: Paper, writer: RevisionWriter, feedback: str, ctx: RunContext
) -> str:
    await report(ctx, "agent", {"agent": section, "state": "redo"})
    await report(ctx, "agent", {"agent": section, "state": "running"})
    text = await writer(section, paper, feedback)
    await report(ctx, "agent", {"agent": section, "state": "done"})
    return text


async def review_flow(paper: Paper, reviewer: Reviewer, writer: RevisionWriter) -> Paper:
    """Return the approved draft with the latest comments and retry counts."""
    draft = deepcopy(paper)
    round_number = 0
    while True:
        await report_stage(round_number, "running")
        reviews = await asyncio.gather(*(review_paper(round_number, name, draft, reviewer) for name in REVIEWER_NAMES))
        draft.reviews = {  # the reviewers of the next round see them
            review["reviewer"]: (f"Score: {review['score']}/10\n" if review["score"] else "") + review["text"]
            for review in reviews
        }
        await show_for_review(round_number, draft)
        answer = await ask_advisor(round_number, reviews)
        if answer["action"] == "approve":
            await report_stage(round_number, "done")
            return draft

        section = answer.get("section")
        if answer["action"] != "redo" or section not in REVISABLE_SECTIONS:
            raise ValueError("Expected approval or a request to revise a paper section.")
        if sum(draft.retries.values()) >= MAX_RETRY:
            raise ValueError("Retry limit reached.")
        attempt = draft.retries.get(section, 0) + 1
        draft.retries[section] = attempt
        text = await rewrite_section(section, attempt, draft, writer, answer.get("feedback") or "")
        setattr(draft, section, text)
        draft = number_citations(draft)
        round_number += 1
