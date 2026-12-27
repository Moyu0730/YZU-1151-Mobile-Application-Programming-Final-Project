"""Run the four paper stages for the web backend."""

import asyncio
import contextvars
import json
from collections.abc import Callable
from dataclasses import asdict
from typing import Any, cast

from agent_framework import RunContext, step, workflow

from core.paper import Paper, Table, figure_label, table_label, title_case
from core.progress import report
from paper_agents import METADATA_WRITER, REVIEWERS, WRITERS
from tools.chart import draw_allocation, draw_chart, draw_cumulative, draw_distribution, draw_flowchart
from tools.checker import check_paper
from tools.citation import sort_references
from tools.exporter import export_paper
from tools.fake_data import generate_fake_data
from workflows.outline_flow import outline_flow
from workflows.review_flow import REVIEWER_NAMES, review_flow
from workflows.writing_flow import writing_flow

# With a 200-word abstract these add up to about 1950 words, inside TOTAL_WORDS (1500-3000).
SECTION_WORDS = {"introduction": 350, "related_work": 400, "method": 400, "results": 350, "conclusion": 250}


def figure_labels(paper: Paper, section: str) -> str:
    """The labels of the figures printed after `section`, numbered in the order of the whole paper."""
    numbers = [number for number, figure in enumerate(paper.figures, start=1) if figure.section == section]
    return ", ".join(figure_label(number) for number in numbers)


async def write_section(section: str, paper: Paper, feedback: str = "") -> str:
    """Use the same writer for the initial draft and advisor revisions."""
    agent = WRITERS[section]
    prompt = f"Write only the {section} in English."
    if section in SECTION_WORDS:
        prompt += f" Write about {SECTION_WORDS[section]} words."
    if section == "method" and paper.tables:
        rows = paper.tables[0].rows
        groups = " and ".join(row[0] for row in rows)
        prompt += f"\nThe study compares two independent groups, {groups}, with n = {rows[0][1]} in each group."
    if section == "method" and paper.measure:
        prompt += f"\nThe outcome is the {paper.measure}: define how it is scored from the observations."
    if section == "method" and paper.method_steps:
        steps = " ".join(f"{number}. {step}" for number, step in enumerate(paper.method_steps, start=1))
        prompt += f"\nDescribe these steps in this order and refer to {figure_labels(paper, 'method')}: {steps}"
    if section == "results":
        prompt += (
            f"\nReport exactly these statistics as plain text (the exporter sets the italics): {paper.statistics}"
            f"\nRefer to {table_label(1)} and to every one of these figures: {figure_labels(paper, 'results')}."
        )
    if section == "results" and paper.measure:
        prompt += f"\nThe Mean and SD in {table_label(1)} are of the {paper.measure}; name it when you report them."
    if section == "related_work":
        prompt += "\nCite every reference of the paper at least once."
    if paper.references:
        prompt += (
            "\nCite only the references of the paper, in APA form: "
            "(Surname, Year), (Surname & Surname, Year) or (Surname et al., Year)."
        )
    prompt += f"\nPaper: {json.dumps(paper.to_dict())}"
    if feedback:
        prompt += f"\nRevise the existing section using this advisor feedback: {feedback}"
    response = await agent.run(prompt)
    text = str(response.text).strip()
    if section == "abstract":  # printed as one paragraph
        text = " ".join(text.split())
    return title_case(text) if section == "title" else text


async def fill_metadata(paper: Paper) -> Paper:
    """Add the fake table, the metadata writer's fields and the figures: two for the Method, three for the Results."""
    fake_data = cast(Callable[..., dict[str, Any]], generate_fake_data.func)  # the plain function under @tool
    data = fake_data()
    table = Table(data["caption"], data["headers"], data["rows"])
    paper = Paper.from_dict({**paper.to_dict(), "tables": [asdict(table)], "statistics": data["statistics"]})
    agent = METADATA_WRITER
    prompt = (
        "Write the authors, keywords, references, measure, method steps and figure captions of the paper"
        " as one JSON object."
        f"\nPaper: {json.dumps(paper.to_dict())}"
    )

    async def ask() -> Any:
        async with agent:  # its MCP servers open and close here
            return await agent.run(prompt)

    # The workflow tracks every task started in its context and cancels them at the advisor pause; the MCP
    # client's background tasks would be among them and take the whole run down. An empty context avoids that.
    response = await asyncio.create_task(ask(), context=contextvars.Context())
    # An invalid reply raises here, so the run fails with the reason.
    reply = json.loads(str(response.text).strip().removeprefix("```json").removesuffix("```"))
    captions = zip(paper.figures, reply["figure_captions"], strict=True)
    uploaded = [{**asdict(figure), "caption": title_case(caption)} for figure, caption in captions]
    drawn = [
        await asyncio.to_thread(draw_flowchart, reply["method_steps"]),
        await asyncio.to_thread(draw_allocation, table, reply["measure"]),
        await asyncio.to_thread(draw_chart, table),
        await asyncio.to_thread(draw_distribution, data["values"]),
        await asyncio.to_thread(draw_cumulative, data["values"]),
    ]
    paper = Paper.from_dict(
        {
            **paper.to_dict(),
            "authors": reply["authors"],
            "keywords": reply["keywords"],
            "references": reply["references"],
            "measure": reply["measure"],
            "method_steps": reply["method_steps"],
            "figures": [*(asdict(figure) for figure in drawn), *uploaded],
        }
    )
    paper.references = sort_references(paper.references)  # the web preview prints them in this order
    return paper


async def review_paper(name: str, paper: Paper) -> tuple[str, str]:
    """Map the team's ordered reviewer list to the names used by the web page."""
    agent = REVIEWERS[REVIEWER_NAMES.index(name)]
    response = await agent.run(
        "Review the paper in English, as plain text without markdown (the page shows it as is). "
        "Its journals, authors and data are invented on purpose: judge it as if they were real "
        "and never ask for real sources. Start with a short verdict on the first line, "
        f"then give your comments on the following lines.\nPaper: {json.dumps(paper.to_dict())}"
    )
    verdict, _, comments = str(response.text).strip().partition("\n")
    return (verdict, comments.strip()) if comments.strip() else ("", verdict)


@step
async def export_approved_paper(paper: Paper, ctx: RunContext) -> tuple[str, str]:
    await report(ctx, "stage", {"stage": "export", "state": "running"})
    await report(ctx, "agent", {"agent": "checker", "state": "running"})
    errors = await asyncio.to_thread(check_paper, paper)
    checks = [{"label": error, "ok": False} for error in errors] or [{"label": "Paper format", "ok": True}]
    await report(ctx, "checks", {"checks": checks})
    await report(ctx, "agent", {"agent": "checker", "state": "done"})
    if errors:
        raise ValueError("\n".join(errors))

    await report(ctx, "agent", {"agent": "exporter", "state": "running"})
    paths = await asyncio.to_thread(export_paper, paper)
    await report(ctx, "agent", {"agent": "exporter", "state": "done"})
    await report(ctx, "stage", {"stage": "export", "state": "done"})
    return paths


@workflow(name="paper_pipeline")
async def paper_pipeline(paper: Paper, ctx: RunContext) -> tuple[str, str]:
    approved_outline = await outline_flow(paper, write_section, ctx)
    draft = await writing_flow(approved_outline, write_section, fill_metadata)
    approved_paper = await review_flow(draft, review_paper, write_section)
    return await export_approved_paper(approved_paper)
