"""Run the four paper stages for the web backend."""

import asyncio
import contextlib
import contextvars
import json
import logging
import re
import threading
from collections.abc import Callable
from copy import copy
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, cast

from agent_framework import Content, Message, RunContext, step, workflow

from core import equation
from core.paper import (
    ABSTRACT_WORDS,
    ABSURDITY,
    CAPITALS,
    CHINESE,
    PLAYFUL,
    TOTAL_WORDS,
    Figure,
    Paper,
    Table,
    figure_label,
    is_chinese,
    links,
    table_label,
    title_case,
)
from core.progress import listener, report
from paper_agents import FIGURE_READER, METADATA_WRITER, REVIEWERS, STYLE_WRITER, TRANSLATOR, WRITERS
from tools.chart import draw_allocation, draw_chart, draw_cumulative, draw_distribution, draw_flowchart
from tools.checker import PRINTED_SECTIONS, check_paper, count_total_words, count_words
from tools.citation import CITATION, cited_numbers, format_reference
from tools.exporter import capitals, export_paper
from tools.fake_data import generate_fake_data
from tools.image_input import load_image
from workflows.outline_flow import outline_flow
from workflows.review_flow import REVIEWER_NAMES, review_flow
from workflows.writing_flow import writing_flow

logger = logging.getLogger(__name__)

# With a 200-word abstract these add up to about 1950 words, inside TOTAL_WORDS (1500-3000).
SECTION_WORDS = {"introduction": 350, "related_work": 400, "method": 400, "results": 350, "conclusion": 250}


EQUATION_NOTES = (
    "\nPrint two equations, each on a line of its own between $$ signs, right after the sentence that introduces it. "
    "Equation (1) is the scoring rule of the outcome for one participant, built from what was observed of that "
    "participant so that it runs from 0 to 100. At least one amount that changes the score must be measured on a "
    # Told why, many methods passed the reason on to the reader.
    "continuous scale in the steps of this study, such as a time, a distance or the position of a slider. "
    "Equation (2) is the test statistic, exactly $$t=(M_T-M_C)/sqrt(SD_T^2/n_T+SD_C^2/n_C)$$. They are numbered "
    "automatically: write no number on the line, and refer to them as Equation (1) and Equation (2). Notation: one "
    "or two letter symbols, _ for an index, ^ for a power, / for a fraction, * for times, sqrt() for a root, only () "
    "to group, no | signs, no LaTeX commands, no words and no spaces, such as $$S=100*(w_1*a/A+w_2*b/B)$$. The rule "
    "adds two parts at most, or it is wider than the column. Define every "
    "symbol in the text after its equation, each between single $ signs, such as $M_T$. "
    "Do not repeat a formula in words."
)


# What the checker and the exporter rely on, whatever the style of the text is.
KEEP_FACTS = (
    "Keep the length, the statistics, the equations, the citations and the figure and table labels exactly as asked, "
    "and never name a real person."
)
# "[Figure 1 here]" in a manuscript marks where the printer puts a figure; the exporter does that itself.
PLACEHOLDER = re.compile(r"\s*[\[(](?:insert )?(?:figure|table) \d+(?: about)? here[\])]", re.IGNORECASE)
# CHINESE in the advisor's own words, English or Chinese (the word for Chinese after one for with, into or translate).
ASKS_FOR_CHINESE = re.compile(
    r"\b(?:in|into|to) (?:traditional )?chinese\b|[\u7528\u6210\u70ba\u8b6f\u7ffb](?:\u7e41\u9ad4)?\u4e2d\u6587",
    re.IGNORECASE,
)
ASKS_FOR_ENGLISH = re.compile(r"\benglish\b|\u82f1\u6587", re.IGNORECASE)
SCORE = re.compile(r"\W*score\W*(\d{1,2})(?:\.\d+)?(?:\s*(?:/|out of)\s*10)?\W*", re.IGNORECASE)


def figure_notes(paper: Paper, section: str) -> str:
    """What the figures printed after `section` show, numbered in the order of the whole paper."""
    return "\n".join(
        f"- {figure_label(number)}, {figure.caption}: {figure.description}"
        for number, figure in enumerate(paper.figures, start=1)
        if figure.section == section
    )


def parse_reply(response: Any) -> Any:
    """Read an agent's JSON reply; an invalid one raises, so the run fails with the reason."""
    return json.loads(str(response.text).strip().removeprefix("```json").removesuffix("```"))


def lost_facts(old: str, new: str) -> list[str]:
    """What a restyled text lacks of the numbers, equations and citations the checker and the exporter need."""

    def cited(text: str) -> set[int]:
        return {number for citation in CITATION.findall(text) for number in cited_numbers(citation)}

    lost = [
        item
        for pattern in (r"\d+(?:\.\d+)?", r"\${1,2}[^$\n]+\${1,2}")
        for item in dict.fromkeys(re.findall(pattern, old))
        if item not in re.findall(pattern, new)
    ]
    lost += [f"[{number}]" for number in sorted(cited(old) - cited(new))]
    return lost + [f"no citation [{number}]" for number in sorted(cited(new) - cited(old))]


def room(section: str, paper: Paper) -> int:
    """The most words a section can have: what the others leave of TOTAL_WORDS."""
    return TOTAL_WORDS[1] - count_total_words(paper) + count_words(getattr(paper, section))


def tell(message: str) -> None:
    """Say in the log of the page that a text is not what was asked for."""
    logger.warning(message)
    if send := listener.get():
        send("log", {"message": message})


async def restyle(section: str, text: str, styles: list[str], limit: int) -> str:
    """Rewrite a finished text in a style, in `limit` words at most.

    The section writers have too many rules to follow to be funny as well.
    """
    agent = STYLE_WRITER
    size = count_words(text)
    shortest, longest = ABSTRACT_WORDS if section == "abstract" else (size * 2 // 3, size * 3 // 2)
    longest = min(longest, limit)
    shortest = min(shortest, longest * 2 // 3)
    prompt = "Style:\n" + "\n".join(styles)
    goal = longest * 4 // 5  # the writer goes over
    prompt += f"\nLength: {(shortest + goal) // 2} words, never more than {goal}."
    if section == "abstract":
        prompt += " One paragraph."
    if section != "method":  # this writer does not see it
        prompt += (
            "\nWhat you add happens around the experiment: change and add nothing in what the groups got, saw or did, "
            "in the materials, in how the outcome was measured and in what the study concludes or recommends."
        )
    prompt += f"\nThe {section} section:\n{text}"
    problem = ""
    for _ in range(3):
        new = clean((await agent.run(prompt + problem)).text)
        if section == "abstract":
            new = " ".join(new.split())
        words, lost = count_words(new), lost_facts(text, new)
        if shortest <= words <= longest and not lost:
            return new
        problem = f"\n\nYour last version had {words} words"
        problem += f" and lacked {', '.join(lost)}" if lost else ""
        problem += f". Correct that and keep the style:\n{new}"
    tell(f"The {section.replace('_', ' ')} keeps its plain style: every styled version lost a fact or was too long")
    return text


async def translate(section: str, paper: Paper, text: str) -> str:
    """The section in Chinese, with everything that the checker and the links of the paper need."""
    agent = TRANSLATOR
    problem = ""
    for _ in range(3):
        new = clean((await agent.run(f"{problem}The section, below the line:\n---\n{text}")).text)
        if section == "abstract":  # printed as one paragraph
            new = " ".join(new.split())
        targets = {name for *_, name in links(new)}
        lost = lost_facts(text, new) + [text[start:end] for start, end, name in links(text) if name not in targets]
        errors = broken_rules(section, paper, new)
        if is_chinese(new) and not lost and not errors:
            return new
        why = f"it lacked {', '.join(lost)}" if lost else "; ".join(errors) or "it was not in Traditional Chinese"
        problem = f"Translate it again. What was wrong with your last version: {why}.\n"
    tell(f"The {section.replace('_', ' ')} was not translated: no version kept every fact")
    return text


def curly(text: str) -> str:
    """The quotation marks and apostrophes of print; the writers mix them with the straight ones of a keyboard."""
    text = re.sub(r"(?<![^\s(\[\u2014\u2018])\"(?=\S)", "\u201c", text)  # an opening mark has a space before it
    text = re.sub(r"(?<![^\s(\[\u2014\u201c])'(?!(?:em|til|tis|twas)\b)(?=\S)", "\u2018", text, flags=re.IGNORECASE)
    return text.replace('"', "\u201d").replace("'", "\u2019")


def clean(reply: Any) -> str:
    text = equation.tidy(PLACEHOLDER.sub("", str(reply)))
    # The writers sometimes mark symbols as *t* although told not to; the exporter sets the italics.
    return curly(re.sub(r"(\*{1,3})(?=\S)([^*\n]+)(?<=\S)\1", r"\2", text))


async def write_section(section: str, paper: Paper, feedback: str = "") -> str:
    """Write or revise a section, then give it the style the user or the advisor asked for."""
    lines = [line.strip() for line in feedback.splitlines() if line.strip()]
    styles = [PLAYFUL[line] for line in lines if line in PLAYFUL]
    rest = [line for line in lines if line not in PLAYFUL and line not in (CAPITALS, CHINESE)]
    text = getattr(paper, section)
    if rest or not lines:  # a style alone changes the text that is there
        text = await draft_section(section, paper, "\n".join(rest))
        if not styles and section not in ("title", "outline") and ABSURDITY[paper.absurdity]:
            styles = [ABSURDITY[paper.absurdity]]
    if styles:
        text = await restyle(section, text, styles, room(section, paper))  # it grows with every style
    asked = CHINESE in lines or ASKS_FOR_CHINESE.search(feedback)
    translated = is_chinese(getattr(paper, section)) and not ASKS_FOR_ENGLISH.search(feedback)  # it stays Chinese
    if section not in ("title", "outline") and (asked or translated) and not is_chinese(text):
        text = await translate(section, paper, text)
    return capitals(text) if CAPITALS in lines else text


def broken_rules(section: str, paper: Paper, text: str) -> list[str]:
    """What the checker has against a new text in a paper that it accepts now."""
    if check_paper(paper):  # not finished, or already in need of a change
        return []
    new = copy(paper)
    setattr(new, section, text)
    return check_paper(new)


async def draft_section(section: str, paper: Paper, feedback: str) -> str:
    """Use the same writer for the initial draft and advisor revisions."""
    agent = WRITERS[section]
    prompt = f"Write only the {section} in English."
    if section in SECTION_WORDS:
        prompt += f" Write about {SECTION_WORDS[section]} words"
        prompt += ", unless the advisor feedback asks for another length." if feedback else "."
    if section == "introduction":
        prompt += (
            "\nWhen you say how the paper goes on, name only the sections it has: Related Work, Method, Results and "
            "Conclusion. It has no Discussion."
        )
    if section == "method" and paper.tables:
        rows = paper.tables[0].rows
        groups = " and ".join(row[0] for row in rows)
        prompt += (
            f"\nThe study is a controlled experiment with two independent groups, {groups}, "
            f"with n={rows[0][1]} in each."
        )
    if section == "method":
        prompt += EQUATION_NOTES
    if section == "method" and paper.measure:
        prompt += f"\nThe outcome is the {paper.measure}: define how it is scored from the observations."
    if section == "method" and paper.method_steps:
        steps = " ".join(f"{number}. {step}" for number, step in enumerate(paper.method_steps, start=1))
        prompt += f"\nDescribe these steps in this order: {steps}"
    if section == "results":
        prompt += (
            f"\nReport exactly these statistics as plain text (the exporter sets the italics): {paper.statistics}"
            f"\nRefer to {table_label(1)}."
        )
    if section in ("title", "outline") and paper.figures:  # only the uploads exist before the metadata
        prompt += (
            "\nThe paper prints the images described in its figures. Build the study around the topic so that "
            "what they show has a clear part in it."
        )
    if section == "outline" and paper.figures:
        prompt += " Name the point each image supports, in the section given for it."
    if section in ("method", "results") and paper.figures:
        prompt += (
            "\nRefer to every one of these figures by its label, where the text needs it, and mention them for the "
            "first time in number order. Introduce one figure per paragraph, two at most, and spread them over the "
            "section, because each is printed right after the paragraph that introduces it. Make each one support a "
            "point: what it shows and what that means for the study, not a list of its shapes. Take facts and numbers "
            "only from its description:"
            f"\n{figure_notes(paper, section)}"
        )
    if section == "conclusion" and paper.figures:
        prompt += (
            "\nTie the discussion to the two or three of these figures that support it best, by label; do not list "
            "them all:"
            f"\n{figure_notes(paper, 'method')}\n{figure_notes(paper, 'results')}"
        )
    if section == "results" and paper.measure:
        prompt += f"\nThe Mean and SD in {table_label(1)} are of the {paper.measure}; name it when you report them."
    if section == "related_work":
        prompt += "\nCite every reference of the paper at least once."
    if section == "abstract":
        prompt += "\nCite nothing and print no equation in the abstract."
    elif paper.references:
        listed = "\n".join(
            f"[{number}] {format_reference(reference).replace('*', '')}"
            for number, reference in enumerate(paper.references, start=1)
        )
        prompt += (
            "\nCite only the references of the paper, in IEEE form: the number in square brackets before the "
            "punctuation, such as [2] or [2, 5]. Never write a year with it; to name the authors, write "
            "Surname and Surname [2], or Surname et al. [2] for three or more. Use square brackets for nothing else."
            f"\n{listed}"
        )
    if section == "outline":  # a number made up here would contradict the data, which come later
        prompt += (
            "\nThe study is a controlled experiment that compares a control group and a treatment group."
            "\nIts only result: the treatment group scored clearly higher than the control group. Nothing else was "
            "compared or counted, so report no other difference between the groups. Tell the result in words, without "
            "any number or statistic and without a remark that they are left out."
        )
    else:
        prompt += "\nWrite statistics without spaces around the signs = and <."
    prompt += "\nWrite about the study in the past tense: nothing about it is pending."
    if section in ("introduction", "related_work", "method"):
        prompt += (
            " This section comes before the results: say nothing about what the study found, and no statistic of it."
        )
    if section not in ("title", "outline", "method"):
        prompt += " The outline was only a plan: where the method tells it differently, the method is right."
    if section in ("outline", "method"):
        prompt += (
            " Its ethics approval, given before it began, is stated once in the method; no other section mentions an "
            "approval or an ethics board, not even as a joke."
        )
    else:  # told that there is one, every abstract mentioned it
        prompt += " Leave out ethics and approvals, also as a joke: only the method is about them."
    data = paper.to_dict()
    if "review" not in feedback.lower():  # with them, the paper admits whatever they criticise, even its own numbers
        data["reviews"] = {}
    prompt += f"\nPaper: {json.dumps(data, ensure_ascii=False)}"
    # The style comes last: in front of the long paper the writers overlooked it.
    if tone := ABSURDITY[paper.absurdity]:
        prompt += f"\nTone: {tone} {KEEP_FACTS}"
    # Sections are written side by side, so only the outline can keep their openings apart.
    if paper.absurdity == "unhinged" and section == "outline":
        prompt += (
            '\nThe first point of every section starts with "Opens with:" and gives the one incident its text begins '
            "with: six different ones that could only happen in a study of this topic, each with another of the "
            "things, animals or people it works with."
        )
    elif paper.absurdity == "unhinged" and section != "title":
        prompt += (
            f'\nThe first sentence tells the incident that the outline gives the {section} after "Opens with:". The '
            "incidents of the other sections belong to them: leave them out."
        )
    if feedback:
        prompt += (
            "\nRewrite the existing section. Carry out every line of the advisor feedback so clearly that it shows in "
            "every paragraph; a voice or style it asks for replaces the academic voice and any tone above. "
            f"{KEEP_FACTS} The advisor feedback: {feedback}"
        )
    problem = ""
    for _ in range(3):
        text = clean((await agent.run(prompt + problem)).text)
        if section == "abstract":  # printed as one paragraph
            text = " ".join(re.sub(rf"\s*{CITATION.pattern}", "", text).split())
        if section == "title":
            text = title_case(text)
        wide, errors = equation.too_wide(text), broken_rules(section, paper, text)
        lost = section == "method" and len([*filter(None, map(equation.display, text.splitlines()))]) < 2
        if not wide and not errors and not lost:
            return text
        problem = "\nWrite the section again."
        if wide:
            problem += (
                f" Your last version had an equation that is too wide for the column: $${wide}$$. Use a shorter one, "
                "in which a sum over many trials is one symbol."
            )
        if lost:
            problem += (
                " Your last version did not print both equations in the notation above, each on a line of its own "
                "between $$ signs."
            )
        if errors:  # found at the export, they would cost the whole paper
            goal = room(section, paper) * 9 // 10  # the writers go over by a few percent
            problem += (
                f" The paper cannot be printed with your last version, which had {count_words(text)} words: "
                f"{'; '.join(errors)}. The section has room for {goal} words: write no more than that, even if the "
                "feedback asks for more."
            )
    if errors:
        tell(f"The {section.replace('_', ' ')} stays as it was, because no new version kept the rules: {errors[0]}")
        return str(getattr(paper, section))
    return text


@step
async def read_figures(paper: Paper, ctx: RunContext) -> Paper:
    """Give every uploaded image a caption, a part in the study and a section, before the title is written."""
    if not paper.figures:
        return paper
    await report(ctx, "stage", {"stage": "outline", "state": "running"})
    await report(ctx, "agent", {"agent": "title", "state": "running"})  # the page has no row for this agent
    agent = FIGURE_READER
    images = [await asyncio.to_thread(load_image, figure.path) for figure in paper.figures]
    prompt = f"Topic: {paper.topic}\nNumber of images: {len(images)}"
    contents = [Content.from_text(prompt), *(Content.from_data(data, media_type) for data, media_type in images)]
    reply = parse_reply(await agent.run(Message("user", contents)))
    if len(reply["figures"]) != len(paper.figures):
        raise ValueError("The AI did not describe every image\nGenerate the paper again.")
    figures = [
        Figure(
            title_case(item["caption"]),
            figure.path,
            "method" if item["section"] == "method" else "results",
            item["description"],
        )
        for figure, item in zip(paper.figures, reply["figures"], strict=True)
    ]
    return replace(paper, figures=figures)


async def fill_metadata(paper: Paper) -> Paper:
    """Add the fake table, the metadata writer's fields and the drawn figures: two for the Method, three for Results."""
    fake_data = cast(Callable[..., dict[str, Any]], generate_fake_data.func)  # the plain function under @tool
    data = fake_data()
    table = Table(data["caption"], data["headers"], data["rows"])
    paper = Paper.from_dict({**paper.to_dict(), "tables": [asdict(table)], "statistics": data["statistics"]})
    agent = METADATA_WRITER
    prompt = (
        "Write the authors, keywords, references, measure and method steps of the paper as one JSON object."
        "\nName no figure or table by its number in the method steps: the numbers are not final yet."
        f"\nPaper: {json.dumps(paper.to_dict(), ensure_ascii=False)}"
    )

    async def ask() -> Any:
        async with agent:  # its MCP servers open and close here
            return await agent.run(prompt)

    # The workflow tracks every task started in its context and cancels them at the advisor pause; the MCP
    # client's background tasks would be among them and take the whole run down. An empty context avoids that.
    response = await asyncio.create_task(ask(), context=contextvars.Context())
    reply = parse_reply(response)
    drawn = [
        await asyncio.to_thread(draw_flowchart, reply["method_steps"]),
        await asyncio.to_thread(draw_allocation, table, reply["measure"]),
        await asyncio.to_thread(draw_chart, table),
        await asyncio.to_thread(draw_distribution, data["values"]),
        await asyncio.to_thread(draw_cumulative, data["values"]),
    ]
    return Paper.from_dict(
        {
            **paper.to_dict(),
            "authors": reply["authors"],
            "keywords": reply["keywords"],
            "references": reply["references"],
            "measure": reply["measure"],
            "method_steps": reply["method_steps"],
            # Method figures first, so the numbers follow the reading order; the uploads close their section.
            "figures": [asdict(figure) for figure in sorted([*drawn, *paper.figures], key=lambda f: f.section)],
        }
    )


async def review_paper(name: str, paper: Paper) -> tuple[int | None, str, str]:
    """Ask one reviewer of the team's ordered list; return the score (None when it gave none), verdict and comments."""
    agent = REVIEWERS[REVIEWER_NAMES.index(name)]
    printed = paper.to_dict()
    del printed["outline"]  # a plan that is not printed: a difference from it is no fault of the paper
    translated = ""
    if any(is_chinese(getattr(paper, section)) for section in PRINTED_SECTIONS):
        translated = " A section in Chinese was translated on purpose: judge what it says, never its language."
    response = await agent.run(
        "Review the paper in English, as plain text without markdown (the page shows it as is). "
        "Its journals, authors and data are invented on purpose: judge it as if they were real "
        "and never ask for real sources. Lines between $$ signs are printed as numbered equations; "
        "use no $ signs in your reply. Citations such as [2] count through its list of references. "
        "Its sections are fixed: Introduction, Related Work, Method, Results and Conclusion. Never call another one "
        "missing or ask for it, such as a Discussion: name the section of these that should carry the point. "
        "Write the score of the paper on the first line as Score: N/10, a whole number from 1 to 10, a short verdict "
        "on the second line, and your comments on the following lines. When the paper holds reviews, they are about "
        "the version before: score higher what got better and lower what got worse."
        + translated
        + f"\nPaper: {json.dumps(printed, ensure_ascii=False)}"
    )
    text = str(response.text).strip()
    score = None
    if match := SCORE.match(text):
        text = text[match.end() :]
        score = int(match[1]) if 1 <= int(match[1]) <= 10 else None
    verdict, _, comments = text.partition("\n")
    return (score, verdict, comments.strip()) if comments.strip() else (score, "", verdict)


async def export_or_clean_up(paper: Paper) -> tuple[str, str]:
    """Export in a thread. A cancelled run cannot stop it, so the thread deletes what nobody will get."""
    made: list[str] = []
    abandoned = threading.Event()

    def delete() -> None:
        for path in made:
            with contextlib.suppress(OSError):
                Path(path).unlink(missing_ok=True)

    def export() -> tuple[str, str]:
        paths = export_paper(paper)
        made.extend(paths)
        if abandoned.is_set():
            delete()
        return paths

    try:
        return await asyncio.to_thread(export)
    except asyncio.CancelledError:
        abandoned.set()
        delete()  # when the thread had just finished
        raise


@step
async def export_approved_paper(paper: Paper, ctx: RunContext) -> tuple[str, str]:
    await report(ctx, "stage", {"stage": "export", "state": "running"})
    await report(ctx, "agent", {"agent": "checker", "state": "running"})
    errors = await asyncio.to_thread(check_paper, paper)
    checks = [{"label": error, "ok": False} for error in errors] or [{"label": "Paper Formatted", "ok": True}]
    await report(ctx, "checks", {"checks": checks})
    await report(ctx, "agent", {"agent": "checker", "state": "done"})
    if errors:
        raise ValueError(
            "\n".join(("The paper breaks the format rules, so no file was made", *errors, "Generate the paper again."))
        )

    await report(ctx, "agent", {"agent": "exporter", "state": "running"})
    paths = await export_or_clean_up(paper)
    await report(ctx, "agent", {"agent": "exporter", "state": "done"})
    await report(ctx, "stage", {"stage": "export", "state": "done"})
    return paths


@workflow(name="paper_pipeline")
async def paper_pipeline(paper: Paper, ctx: RunContext) -> tuple[str, str]:
    paper = await read_figures(paper)
    approved_outline = await outline_flow(paper, write_section, ctx)
    draft = await writing_flow(approved_outline, write_section, fill_metadata)
    approved_paper = await review_flow(draft, review_paper, write_section)
    return await export_approved_paper(approved_paper)
