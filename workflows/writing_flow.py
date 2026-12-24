"""Write the paper after the advisor approves its title and outline."""

import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy

from agent_framework import RunContext, step

from core.paper import BODY_SECTIONS, Paper
from core.progress import report

Writer = Callable[[str, Paper], Awaitable[str]]
PARALLEL_SECTIONS = BODY_SECTIONS[:-1]  # The conclusion needs the completed abstract.


@step(replay_key=lambda name, paper, writer: name)
async def write_section(name: str, paper: Paper, writer: Writer, ctx: RunContext) -> str:
    """Keep the agent call and its progress events together on advisor resume."""
    await report(ctx, "agent", {"agent": name, "state": "running"})
    text = await writer(name, paper)
    await report(ctx, "agent", {"agent": name, "state": "done"})
    return text


@step
async def report_stage(state: str, ctx: RunContext) -> None:
    await report(ctx, "stage", {"stage": "writing", "state": state})


@step(replay_key=lambda phase, paper: phase)
async def publish_paper(phase: str, paper: Paper, ctx: RunContext) -> None:
    await report(ctx, "paper", paper.to_dict())


async def writing_flow(paper: Paper, writer: Writer) -> Paper:
    """Run inside a workflow and return a draft without changing its input."""
    draft = deepcopy(paper)
    await report_stage("running")

    # All four writers read the same approved outline before any text is added.
    texts = await asyncio.gather(*(write_section(name, draft, writer) for name in PARALLEL_SECTIONS))
    for name, text in zip(PARALLEL_SECTIONS, texts, strict=True):
        setattr(draft, name, text)
    await publish_paper("body", draft)

    draft.abstract = await write_section("abstract", draft, writer)
    await publish_paper("abstract", draft)
    draft.conclusion = await write_section("conclusion", draft, writer)
    await publish_paper("conclusion", draft)
    await report_stage("done")
    return draft
