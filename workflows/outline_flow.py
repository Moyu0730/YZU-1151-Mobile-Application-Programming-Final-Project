"""Draft a title and outline, then wait for the advisor's approval."""

from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any

from agent_framework import RunContext, step

from core.paper import MAX_RETRY, Paper
from core.progress import report

OutlineWriter = Callable[[str, Paper, str], Awaitable[str]]


@step(replay_key=lambda section, attempt, paper, writer, feedback: f"{section}-{attempt}")
async def draft_section(
    section: str, attempt: int, paper: Paper, writer: OutlineWriter, feedback: str, ctx: RunContext
) -> str:
    if attempt:
        await report(ctx, "agent", {"agent": section, "state": "redo"})
        await report(ctx, "stage", {"stage": "outline", "state": "running"})
    await report(ctx, "agent", {"agent": section, "state": "running"})
    text = await writer(section, paper, feedback)
    await report(ctx, "agent", {"agent": section, "state": "done"})
    return text


@step(replay_key=lambda attempt, paper: str(attempt))
async def show_for_review(attempt: int, paper: Paper, ctx: RunContext) -> None:
    await report(ctx, "paper", paper.to_dict())
    await report(ctx, "stage", {"stage": "outline", "state": "review"})


@step(replay_key=lambda attempt: str(attempt))
async def review_outline(attempt: int, ctx: RunContext) -> dict[str, Any]:
    # The backend sends only the latest answer. Cache each completed review for later resumes.
    answer: dict[str, Any] = await ctx.request_info(
        {"kind": "outline", "reviews": []}, dict, request_id=f"outline-{attempt}"
    )
    return answer


@step
async def report_stage(state: str, ctx: RunContext) -> None:
    await report(ctx, "stage", {"stage": "outline", "state": state})


async def outline_flow(paper: Paper, writer: OutlineWriter, ctx: RunContext) -> Paper:
    """Return the approved draft. Each revision sees the previous outline and the latest feedback."""
    draft = deepcopy(paper)
    await report_stage("running")
    draft.title = await draft_section("title", 0, draft, writer, "")

    feedback = ""
    while True:
        attempt = draft.retries.get("outline", 0)
        draft.outline = await draft_section("outline", attempt, draft, writer, feedback)
        await show_for_review(attempt, draft)
        answer = await review_outline(attempt)
        if answer["action"] == "approve":
            await report_stage("done")
            return draft

        if answer["action"] != "redo" or answer.get("section") != "outline":
            raise ValueError("Expected approval or a request to revise the outline.")
        if attempt >= MAX_RETRY:
            raise ValueError("Outline retry limit reached.")
        draft.retries["outline"] = attempt + 1
        feedback = answer.get("feedback") or ""
