"""Run the four paper stages for the web backend."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import asdict
from importlib import import_module
from typing import Any, cast

from agent_framework import RunContext, step, workflow

from core.paper import Paper, Table, figure_label, table_label
from core.progress import report
from tools.chart import draw_chart, draw_flowchart
from tools.fake_data import generate_fake_data
from workflows.outline_flow import outline_flow
from workflows.review_flow import REVIEWER_NAMES, review_flow
from workflows.writing_flow import writing_flow


def figure_labels(paper: Paper, section: str) -> str:
    """The labels of the figures printed after `section`, numbered in the order of the whole paper."""
    numbers = [number for number, figure in enumerate(paper.figures, start=1) if figure.section == section]
    return " and ".join(figure_label(number) for number in numbers)


async def write_section(section: str, paper: Paper, feedback: str = "") -> str:
    """Use the same writer for the initial draft and advisor revisions."""
    agent = import_module("paper_agents").WRITERS[section]
    prompt = f"Write only the {section} in English."
    if section == "method" and paper.method_steps:
        steps = " ".join(f"{number}. {step}" for number, step in enumerate(paper.method_steps, start=1))
        prompt += f"\nDescribe these steps in this order and refer to {figure_labels(paper, 'method')}: {steps}"
    if section == "results":
        prompt += (
            f"\nReport exactly these statistics: {paper.statistics}"
            f"\nRefer to {table_label(1)} and {figure_labels(paper, 'results')}."
        )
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
    return str(response.text).strip()


async def fill_metadata(paper: Paper) -> Paper:
    """Add the fake table, the metadata writer's fields, the Method flowchart (Figure 1) and the chart (Figure 2)."""
    fake_data = cast(Callable[..., dict[str, Any]], generate_fake_data.func)  # the plain function under @tool
    data = fake_data(topic=paper.topic)
    table = Table(data["caption"], data["headers"], data["rows"])
    paper = Paper.from_dict({**paper.to_dict(), "tables": [asdict(table)], "statistics": data["statistics"]})
    agent = import_module("paper_agents").METADATA_WRITER
    response = await agent.run(
        "Write the authors, keywords, references, method steps and figure captions of the paper as one JSON object."
        f"\nPaper: {json.dumps(paper.to_dict())}"
    )
    # An invalid reply raises here, so the run fails with the reason.
    reply = json.loads(str(response.text).strip().removeprefix("```json").removesuffix("```"))
    captions = zip(paper.figures, reply["figure_captions"], strict=True)
    uploaded = [{**asdict(figure), "caption": caption} for figure, caption in captions]
    flowchart = await asyncio.to_thread(draw_flowchart, reply["method_steps"])
    chart = await asyncio.to_thread(draw_chart, table)
    return Paper.from_dict(
        {
            **paper.to_dict(),
            "authors": reply["authors"],
            "keywords": reply["keywords"],
            "references": reply["references"],
            "method_steps": reply["method_steps"],
            "figures": [asdict(flowchart), asdict(chart), *uploaded],
        }
    )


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
    draft = await writing_flow(approved_outline, write_section, fill_metadata)
    approved_paper = await review_flow(draft, review_paper, write_section)
    return await export_approved_paper(approved_paper)
