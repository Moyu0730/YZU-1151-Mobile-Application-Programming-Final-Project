"""Write the paper after the advisor approves its title and outline."""

import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy

from agent_framework import RunContext, step

from core.paper import BODY_SECTIONS, Paper
from core.progress import report
from tools.citation import number_citations

Writer = Callable[[str, Paper], Awaitable[str]]
Metadata = Callable[[Paper], Awaitable[Paper]]
PARALLEL_SECTIONS = [name for name in BODY_SECTIONS if name not in ("method", "conclusion")]


@step(replay_key=lambda name, paper, writer: name)
async def write_section(name: str, paper: Paper, writer: Writer, ctx: RunContext) -> str:
    """Keep the agent call and its progress events together on advisor resume."""
    await report(ctx, "agent", {"agent": name, "state": "running"})
    text = await writer(name, paper)
    await report(ctx, "agent", {"agent": name, "state": "done"})
    return text


@step(replay_key=lambda paper, fill: "metadata")
async def add_metadata(paper: Paper, fill: Metadata, ctx: RunContext) -> Paper:
    """Fill the table, chart, authors, keywords, references and captions once; a resume replays the result."""
    await report(ctx, "agent", {"agent": "metadata", "state": "running"})
    filled = await fill(paper)
    await report(ctx, "agent", {"agent": "metadata", "state": "done"})
    return filled


@step
async def report_stage(state: str, ctx: RunContext) -> None:
    await report(ctx, "stage", {"stage": "writing", "state": state})


@step(replay_key=lambda phase, paper: phase)
async def publish_paper(phase: str, paper: Paper, ctx: RunContext) -> None:
    await report(ctx, "paper", paper.to_dict())


async def writing_flow(paper: Paper, writer: Writer, fill_metadata: Metadata) -> Paper:
    """Run inside a workflow and return a draft without changing its input."""
    await report_stage("running")
    draft = await add_metadata(deepcopy(paper), fill_metadata)
    await publish_paper("metadata", draft)

    # What was done is decided in the method; the three other writers read it and work at the same time.
    draft.method = await write_section("method", draft, writer)
    texts = await asyncio.gather(*(write_section(name, draft, writer) for name in PARALLEL_SECTIONS))
    for name, text in zip(PARALLEL_SECTIONS, texts, strict=True):
        setattr(draft, name, text)
    draft = number_citations(draft)
    await publish_paper("body", draft)

    draft.abstract = await write_section("abstract", draft, writer)
    await publish_paper("abstract", draft)
    draft.conclusion = await write_section("conclusion", draft, writer)
    draft = number_citations(draft)
    await publish_paper("conclusion", draft)
    await report_stage("done")
    return draft
