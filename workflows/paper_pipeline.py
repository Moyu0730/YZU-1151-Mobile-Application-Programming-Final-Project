"""Run the four paper stages for the web backend."""

import asyncio
import json
from importlib import import_module

from agent_framework import RunContext, step, workflow

from core.paper import Paper
from core.progress import report
from workflows.outline_flow import outline_flow
from workflows.review_flow import REVIEWER_NAMES, review_flow
from workflows.writing_flow import writing_flow


async def write_section(section: str, paper: Paper, feedback: str = "") -> str:
    """Use the same writer for the initial draft and advisor revisions."""
    agent = import_module("paper_agents").WRITERS[section]
    prompt = f"Write only the {section} in English.\nPaper: {json.dumps(paper.to_dict())}"
    if feedback:
        prompt += f"\nRevise the existing section using this advisor feedback: {feedback}"
    response = await agent.run(prompt)
    return str(response.text).strip()


async def review_paper(name: str, paper: Paper) -> tuple[str, str]:
    """Map the team's ordered reviewer list to the names used by the web page."""
    agent = import_module("paper_agents").REVIEWERS[REVIEWER_NAMES.index(name)]
    response = await agent.run(
        "Review the paper in English. Start with a short verdict on the first line, "
        f"then give your comments on the following lines.\nPaper: {json.dumps(paper.to_dict())}"
    )
    verdict, _, comments = str(response.text).strip().partition("\n")
    return (verdict, comments.strip()) if comments.strip() else ("", verdict)


@step
async def export_approved_paper(paper: Paper, ctx: RunContext) -> tuple[str, str]:
    await report(ctx, "stage", {"stage": "export", "state": "running"})
    await report(ctx, "agent", {"agent": "checker", "state": "running"})
    checker = import_module("tools.checker")
    errors = await asyncio.to_thread(checker.check_paper, paper)
    checks = [{"label": error, "ok": False} for error in errors] or [{"label": "Paper format", "ok": True}]
    await report(ctx, "checks", {"checks": checks})
    await report(ctx, "agent", {"agent": "checker", "state": "done"})
    if errors:
        raise ValueError("\n".join(errors))

    await report(ctx, "agent", {"agent": "exporter", "state": "running"})
    exporter = import_module("tools.exporter")
    paths: tuple[str, str] = await asyncio.to_thread(exporter.export_paper, paper)
    await report(ctx, "agent", {"agent": "exporter", "state": "done"})
    await report(ctx, "stage", {"stage": "export", "state": "done"})
    return paths


@workflow(name="paper_pipeline")
async def paper_pipeline(paper: Paper, ctx: RunContext) -> tuple[str, str]:
    approved_outline = await outline_flow(paper, write_section, ctx)
    draft = await writing_flow(approved_outline, write_section)
    approved_paper = await review_flow(draft, review_paper, write_section)
    return await export_approved_paper(approved_paper)
