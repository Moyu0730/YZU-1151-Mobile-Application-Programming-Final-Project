import asyncio
import contextvars
import json
import threading
from collections.abc import Callable
from dataclasses import asdict
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from agent_framework import RunContext, workflow
from test_checker import make_paper

from app_web import Run, drive, find_pipeline
from core.paper import ABSURDITY, BODY_SECTIONS, CAPITALS, CHINESE, PLAYFUL, SECTIONS, TOTAL_WORDS, Figure, Paper
from core.progress import listener

UPLOADED = Figure("", "output/cloud.png")
READ = Figure("A Cloud in a Pot", "output/cloud.png", "method", "A cloud in a pot, the subject of the study.")
CHART = Figure("Mean Scores", "output/chart.png", description="Control 50.00, Treatment 60.00")
DISTRIBUTION = Figure("Distribution", "output/distribution.png")
CUMULATIVE = Figure("Cumulative", "output/cumulative.png")
ALLOCATION = Figure("Allocation", "output/allocation.png", section="method")
FLOWCHART = Figure("Flowchart", "output/flowchart.png", section="method")
EQUATIONS = "\n\n$$S=R/20$$\n\n$$t=(M_T-M_C)/E$$"  # a method without them is written again
METADATA = {
    "authors": [{"name": "Quill Wafflequark", "affiliation": "University of Nowhere"}],
    "keywords": ["clouds", "gardening", "nonsense"],
    "references": [
        {
            "authors": [author],
            "year": 2021,
            "title": "Clouds",
            "journal": "J",
            "volume": 1,
            "issue": 2,
            "pages": "1-9",
        }
        for author in ("Snorbett, B.", "Blunderwick, A.")  # numbered later by the first citation
    ],
    "method_steps": ["Plant clouds", "Water them"],
    "measure": "Cloud Growth Score",
}


class Fake:
    def __init__(self, func: Callable[..., Any]) -> None:
        self.func = func

    def __call__(self, *args: Any) -> Any:
        return self.func(*args)


@pytest.mark.parametrize("revise", [False, True])
@pytest.mark.parametrize("errors", [[], ["Missing references"]])
def test_paper_pipeline(monkeypatch: pytest.MonkeyPatch, revise: bool, errors: list[str]) -> None:
    calls: list[str] = []
    exported: list[Paper] = []

    class FakeAgent:
        def __init__(self, name: str) -> None:
            self.name = name

        async def __aenter__(self) -> "FakeAgent":
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def run(self, prompt: Any) -> SimpleNamespace:
            calls.append(self.name)
            if self.name == "figures":  # gets the images themselves, before the title is written
                assert calls == ["figures"]
                assert [content.type for content in prompt.contents] == ["text", "data"]
                item = {**asdict(READ), "caption": "A Cloud In A Pot"}  # the pipeline fixes it to APA title case
                return SimpleNamespace(text=json.dumps({"figures": [item]}))
            data, _, revision = prompt.split("Paper: ", 1)[1].partition("\nRewrite the existing section.")
            feedback = revision.partition("The advisor feedback: ")[2]
            paper = Paper.from_dict(json.loads(data))
            if self.name in ("title", "outline", "metadata"):
                assert paper.figures == [READ]
                assert not paper.references
            else:
                assert paper.figures == [FLOWCHART, ALLOCATION, READ, CHART, DISTRIBUTION, CUMULATIVE]
                assert paper.keywords == METADATA["keywords"]
                assert ("B. Snorbett, \u201cClouds,\u201d J, vol. 1" in prompt) == (self.name in BODY_SECTIONS)
            assert ("Report exactly these statistics as plain text (the exporter sets the italics): t(" in prompt) == (
                self.name == "results"
            )
            assert ("The paper prints the images" in prompt) == (self.name in ("title", "outline"))
            upload_line = "- Figure 3, A Cloud in a Pot: A cloud in a pot, the subject of the study."
            assert (upload_line in prompt) == (self.name in ("method", "conclusion"))
            chart_line = "- Figure 4, Mean Scores: Control 50.00, Treatment 60.00"
            assert (chart_line in prompt) == (self.name in ("results", "conclusion"))
            assert ("one figure per paragraph, two at most" in prompt) == (self.name in ("method", "results"))
            assert ("in this order: 1. Plant clouds 2. Water them" in prompt) == (self.name == "method")
            assert ("Cite every reference" in prompt) == (self.name == "related_work")
            assert ("It has no Discussion" in prompt) == (self.name == "introduction")
            assert ("nothing about it is pending" in prompt) == (self.name not in ("metadata", *names))
            assert ("without any number or statistic" in prompt) == (self.name == "outline")
            assert ("Its only result: the treatment group scored" in prompt) == (self.name == "outline")
            assert ("Its ethics approval" in prompt) == (self.name in ("outline", "method"))
            before_results = ("introduction", "related_work", "method")
            assert ("comes before the results" in prompt) == (self.name in before_results)
            assert ("a controlled experiment" in prompt) == (self.name in ("outline", "method"))
            assert "M=5.21" not in prompt, "an example number ends up in the paper"
            if self.name in ("introduction", "related_work", "method", "results", "conclusion"):
                assert " Write about " in prompt
            assert ("two independent groups, Control and Treatment, with n=" in prompt) == (self.name == "method")
            assert ("exactly $$t=(M_T-M_C)/sqrt(" in prompt) == (self.name == "method")
            assert ("The outcome is the Cloud Growth Score: define" in prompt) == (self.name == "method")
            assert ("are of the Cloud Growth Score; name it" in prompt) == (self.name == "results")
            if self.name == "metadata":
                # Run outside the workflow's context, so tasks it starts (MCP clients) are not cancelled at a pause.
                assert len(contextvars.copy_context()) == 0
                assert paper.tables[0].headers == ["Group", "n", "Mean", "SD"]
                assert paper.statistics.startswith("t(")
                return SimpleNamespace(text=f"```json\n{json.dumps(METADATA)}\n```")
            if self.name == "title":
                return SimpleNamespace(text=f"study Of {paper.topic}")  # the pipeline fixes the case
            if self.name == "outline":
                assert paper.title == "Study of Clouds"
                return SimpleNamespace(text=f"Outline {feedback}".strip())
            if self.name == "abstract":
                return SimpleNamespace(text="*abstract*\n\nin **two** paragraphs [1], p < .001")
            outline = "Outline Add a survey" if revise else "Outline"
            assert paper.outline == ("" if self.name in names else outline), "the reviewers see what is printed"
            if self.name == "related_work":
                return SimpleNamespace(text="Seen in [2] and [1]")
            if self.name in SECTIONS:
                equations = EQUATIONS if self.name == "method" else ""
                return SimpleNamespace(text=f"{self.name} {feedback}".strip() + equations)
            assert paper.conclusion == "conclusion"
            assert paper.abstract == "abstract in two paragraphs, p<.001"
            assert [item.authors for item in paper.references] == [["Blunderwick, A."], ["Snorbett, B."]]
            assert paper.related_work == "Seen in [1] and [2]"
            assert "plain text without markdown" in prompt
            assert "never ask for real sources" in prompt
            assert "Its sections are fixed" in prompt
            return SimpleNamespace(text=f"Score: 6/10\nRevise\n{self.name} on {paper.method.removesuffix(EQUATIONS)}")

    def check_paper(paper: Paper) -> list[str]:
        calls.append("checker")
        assert paper.method == ("method Explain the sample" if revise else "method") + EQUATIONS
        return errors

    def export_paper(paper: Paper) -> tuple[str, str]:
        calls.append("exporter")
        exported.append(paper)
        return "output/paper.docx", "output/paper.pdf"

    names = ("strict", "savage", "off_topic")
    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "WRITERS", {name: FakeAgent(name) for name in SECTIONS})
    monkeypatch.setattr(module, "REVIEWERS", [FakeAgent(name) for name in names])
    monkeypatch.setattr(module, "METADATA_WRITER", FakeAgent("metadata"))
    monkeypatch.setattr(module, "FIGURE_READER", FakeAgent("figures"))
    monkeypatch.setattr(module, "load_image", lambda path: (b"png-bytes", "image/png"))
    monkeypatch.setattr(module, "draw_chart", lambda table: CHART)
    monkeypatch.setattr(module, "draw_flowchart", lambda steps: FLOWCHART)
    monkeypatch.setattr(module, "draw_allocation", lambda table, measure: ALLOCATION)
    monkeypatch.setattr(module, "draw_distribution", lambda values: DISTRIBUTION)
    monkeypatch.setattr(module, "draw_cumulative", lambda values: CUMULATIVE)
    # MAF hashes the functions the workflow reaches, closures included, and refuses to resume when the hash
    # changes; these two record into `calls`, so they are wrapped in objects the hash leaves out.
    monkeypatch.setattr(module, "check_paper", Fake(check_paper))
    monkeypatch.setattr(module, "broken_rules", lambda section, paper, text: [])  # it asks the checker as well
    monkeypatch.setattr(module, "export_paper", Fake(export_paper))

    async def run() -> None:
        pipeline = find_pipeline()
        backend = Run()
        paper = Paper(topic="Clouds", figures=[UPLOADED])
        task = asyncio.create_task(drive(backend, pipeline, paper))
        events = []
        requests: list[str] = []
        async with asyncio.timeout(5):
            while True:
                event, data = await backend.events.get()
                events.append((event, data))
                if event in ("done", "failed"):
                    break
                if event != "request":
                    continue
                assert not exported
                assert "checker" not in calls
                kind = data["kind"]
                requests.append(kind)
                answer = {"request_id": data["request_id"], "action": "approve"}
                if kind == "review":
                    method = "method Explain the sample" if requests.count("review") == 2 else "method"
                    assert data["reviews"] == [
                        {"reviewer": name, "score": 6, "verdict": "Revise", "text": f"{name} on {method}"}
                        for name in names
                    ]
                if revise and requests.count(kind) == 1:
                    section, feedback = (
                        ("outline", "Add a survey") if kind == "outline" else ("method", "Explain the sample")
                    )
                    answer.update(action="redo", section=section, feedback=feedback)
                await backend.answers.put(answer)
            await task

        assert requests == (["outline", "outline", "review", "review"] if revise else ["outline", "review"])
        assert [data["stage"] for event, data in events if event == "stage" and data["state"] == "done"] == [
            "outline",
            "writing",
            "review",
            *([] if errors else ["export"]),
        ]
        assert [data for event, data in events if event == "checks"] == [
            {"checks": [{"label": errors[0] if errors else "Paper Formatted", "ok": not errors}]}
        ]
        assert calls.count("metadata") == 1
        assert calls.count("figures") == 1  # a resume after an advisor pause does not look again
        for name in (*SECTIONS, *names):
            assert calls.count(name) == 1 + int(revise and name in ("outline", "method", *names))
        assert calls.count("checker") == 1
        if errors:
            assert events[-1][0] == "failed"
            assert events[-1][1]["message"].endswith(f"no file was made\n{errors[0]}\nGenerate the paper again.")
            assert not exported
            assert not backend.files
        else:
            assert events[-1] == ("done", {})
            assert backend.files == {"docx": "output/paper.docx", "pdf": "output/paper.pdf"}
            assert len(exported) == 1
            assert exported[0].retries == ({"outline": 1, "method": 1} if revise else {})
            explained = " Explain the sample" if revise else ""
            assert exported[0].reviews == {name: f"Score: 6/10\n{name} on method{explained}" for name in names}

    asyncio.run(run())


def test_capital_letters_need_no_writer(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: list[str] = []

    class Writer:
        async def run(self, prompt: str) -> SimpleNamespace:
            prompts.append(prompt)
            return SimpleNamespace(text="Shorter, p < .05")

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "WRITERS", {"results": Writer()})
    paper = Paper(topic="Clouds", results="Clouds grow, p<.001")
    assert asyncio.run(module.write_section("results", paper, CAPITALS)) == "CLOUDS GROW, p<.001"
    assert not prompts
    text = asyncio.run(module.write_section("results", paper, f"Cut the repetition\n{CAPITALS}"))
    assert text == "SHORTER, p<.05"
    assert prompts[0].endswith("advisor feedback: Cut the repetition")
    assert "Tone:" not in prompts[0]


def test_a_writer_sees_the_reviews_only_when_the_advisor_asks_about_them(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: list[str] = []

    class Writer:
        async def run(self, prompt: str) -> SimpleNamespace:
            prompts.append(prompt)
            return SimpleNamespace(text="Clouds grow.")

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "WRITERS", {"results": Writer()})
    paper = Paper(topic="Clouds", reviews={"strict": "The scores are impossible"})
    for feedback in ("Say what each figure shows", "Answer the strict Reviewer"):
        asyncio.run(module.draft_section("results", paper, feedback))
    assert ["The scores are impossible" in prompt for prompt in prompts] == [False, True]
    assert paper.reviews, "the page still shows them"


def test_a_too_wide_or_missing_equation_is_written_again(monkeypatch: pytest.MonkeyPatch) -> None:
    wide = "+".join(f"r_{number}" for number in range(20))
    test = "The test:\n$$t=(M_T-M_C)/E$$\nIt decides."
    replies = [f"The sum:\n$$S={wide}$$\n{test}", test, f"The sum:\n$$S=R/20$$\n{test}"]
    prompts: list[str] = []

    class Writer:
        async def run(self, prompt: str) -> SimpleNamespace:
            prompts.append(prompt)
            return SimpleNamespace(text=replies[len(prompts) - 1])

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "WRITERS", {"method": Writer()})
    text = asyncio.run(module.draft_section("method", Paper(topic="Clouds"), ""))
    assert "$$S=R/20$$" in text
    assert len(prompts) == 3
    assert f"too wide for the column: $$S={wide}$$" in prompts[1]
    assert "both equations" not in prompts[1]
    assert "both equations" in prompts[2]


def test_feedback_cannot_make_a_paper_that_the_export_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    replies: list[str] = []
    prompts: list[str] = []

    class Writer:
        async def run(self, prompt: str) -> SimpleNamespace:
            prompts.append(prompt)
            return SimpleNamespace(text=replies.pop(0))

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "WRITERS", {"results": Writer()})
    paper = make_paper()
    old, cited = paper.results, "They nap [4\u201312]."

    def write(*answers: str) -> str:
        prompts.clear()
        replies[:] = answers
        return str(asyncio.run(module.write_section("results", paper, "Much longer")))

    long, fits = "nap " * 2000 + cited, "nap " * 900 + cited
    assert write(long, fits) == fits
    assert "which had 2003 words: Total length is 3506 words; it must be between 1500 and 3000" in prompts[1]
    assert write("nap " * 300, fits) == fits
    assert "Reference is not cited in the text: [4] Work 4" in prompts[1]
    assert "room for 1347 words: write no more than that, even if the feedback" in prompts[1]
    sent: list[tuple[str, dict[str, Any]]] = []
    token = listener.set(lambda event, data: sent.append((event, data)))
    assert write(long, long, long) == old, "the old text is better than a paper without an export"
    listener.reset(token)
    assert [event for event, _ in sent] == ["log"], "the advisor hears that the feedback changed nothing"
    paper.conclusion = ""
    assert write(long) == long, "a paper that is not finished has no such rules yet"


def test_unhinged_sections_open_with_their_own_incident(monkeypatch: pytest.MonkeyPatch) -> None:
    class Writer:
        async def run(self, prompt: str) -> SimpleNamespace:
            return SimpleNamespace(text=prompt)

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "WRITERS", {name: Writer() for name in SECTIONS})

    def prompt(section: str, absurdity: str) -> str:
        return str(asyncio.run(module.draft_section(section, Paper(topic="Clouds", absurdity=absurdity), "")))

    assert "six different ones" in prompt("outline", "unhinged")
    for section in SECTIONS[2:]:
        assert f"the outline gives the {section} after \u201cOpens with:\u201d" in prompt(section, "unhinged")
    assert "opens with:" not in prompt("title", "unhinged").lower()
    assert "Opens with:" not in prompt("outline", "odd") + prompt("results", "deadpan")


def test_marks_for_the_printer_are_not_printed() -> None:
    clean = import_module("workflows.paper_pipeline").clean
    assert clean("It fell.  \n[Figure 1 here]\n\nFigure 2 shows it. [Insert Table 1 about here]") == (
        "It fell.\n\nFigure 2 shows it."
    )
    assert clean("As (Figure 1) shows here [2].") == "As (Figure 1) shows here [2]."


def test_quotes_of_a_paper_are_those_of_print() -> None:
    clean = import_module("workflows.paper_pipeline").clean
    assert clean('("Why?") "Wait\u2014" Ann said.') == "(\u201cWhy?\u201d) \u201cWait\u2014\u201d Ann said."
    assert clean("Cohen's 'cats' sent 'em") == "Cohen\u2019s \u2018cats\u2019 sent \u2019em"
    assert clean("*\"It is 'odd',\"* she said") == "\u201cIt is \u2018odd\u2019,\u201d she said"


def test_a_section_is_translated(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    replies: list[str] = []
    drafts: list[str] = []

    class FakeAgent:
        def __init__(self, name: str) -> None:
            self.name = name

        async def run(self, prompt: str) -> SimpleNamespace:
            calls.append(self.name)
            prompts.append(prompt)
            source = replies if self.name == "translator" else drafts
            return SimpleNamespace(text=source.pop(0) if source else "Naps help, see Figure 3 [2].")

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "WRITERS", {"results": FakeAgent("writer"), "outline": FakeAgent("writer")})
    monkeypatch.setattr(module, "TRANSLATOR", FakeAgent("translator"))
    english = "Naps help, see Figure 3 [2]."
    chinese = "\u5348\u7761\u5c0d\u6240\u6709\u53d7\u8a66\u8005\u90fd\u6709\u5e6b\u52a9\uff0c\u898bFigure 3 [2]\u3002"
    paper = Paper(topic="Naps", results=english)
    prompts: list[str] = []

    def write(feedback: str, *answers: str, section: str = "results") -> str:
        calls.clear()
        prompts.clear()
        replies[:] = answers
        return str(asyncio.run(module.write_section(section, paper, feedback)))

    assert write(CHINESE, chinese) == chinese
    assert calls == ["translator"], "the text itself is translated, not a new one"
    assert write(CHINESE, english, chinese.replace("Figure", "\u5716"), chinese) == chinese
    assert "it was not in Traditional Chinese" in prompts[1]
    assert "it lacked Figure 3" in prompts[2]
    assert write(CHINESE, english, english, english) == english, "a complete text is better than a broken one"
    for request in (
        "\u6574\u6bb5\u7ffb\u8b6f\u6210\u4e2d\u6587",
        "\u8acb\u7528\u4e2d\u6587\u5beb",
        "Write it in Chinese",
    ):
        assert write(request, chinese) == chinese, "in the words of the advisor"
        assert calls == ["writer", "translator"]
    assert write("\u8acb\u6539\u77ed\u4e00\u9ede") == english, "feedback in Chinese alone asks for no translation"
    simplified = (
        "\u5348\u7761\u5bf9\u6240\u6709\u53d7\u8bd5\u8005\u90fd\u6709\u5e2e\u52a9\uff0c\u89c1Figure 3 [2]\u3002"
    )
    assert write(CHINESE, simplified, chinese) == chinese, "Traditional, never Simplified"
    drafts.append(simplified)
    assert write("In Chinese", chinese) == chinese, "also when the writer wrote Chinese itself"
    paper.results = chinese
    assert write("Shorter", chinese) == chinese, "a translated section stays Chinese"
    assert write("Write it in English again") == english
    assert write("In Chinese", section="outline") == english, "the writers work from an English outline"


def test_a_style_is_applied_after_the_writer(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    replies: list[str] = []

    class FakeAgent:
        def __init__(self, name: str) -> None:
            self.name = name

        async def run(self, prompt: str) -> SimpleNamespace:
            calls.append(self.name)
            if self.name == "writer":
                return SimpleNamespace(text="Naps help, p<.001 [2]. See $a$ now.")
            assert prompt.startswith(f"Style:\n{expected_style}\n")
            limit = len(paper.results.split()) * 4 // 3
            assert f"never more than {limit * 9 // 10}." in prompt or paper.introduction, "a goal below the limit"
            return SimpleNamespace(text=replies.pop(0))

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "WRITERS", {"results": FakeAgent("writer")})
    monkeypatch.setattr(module, "STYLE_WRITER", FakeAgent("style"))
    paper = Paper(topic="Naps", results="Naps help, p<.001 [2]. See $a$ now.")

    def write(feedback: str, *answers: str) -> str:
        calls.clear()
        replies[:] = answers
        return str(asyncio.run(module.write_section("results", paper, feedback)))

    good = "Arr, naps help, p<.001 [2]. See $a$ now."
    expected_style = PLAYFUL["Talk like a pirate"]
    assert write("Talk like a pirate", good) == good
    assert calls == ["style"], "a style alone needs no writer"
    lost = [
        "Arr, naps help [2]. See $a$ now.",
        "Arr, naps, p<.001 [3]. See $a$ now.",
        "Arr, p<.001 [2]. See it now, ye.",
    ]
    assert write("Talk like a pirate", lost[0], good) == good, "a text that lost a fact is written again"
    assert write("Talk like a pirate", *lost) == paper.results, "the plain text is better than a broken one"
    assert write(f"Talk like a pirate\nShorter\n{CAPITALS}", good) == "ARR, NAPS HELP, p<.001 [2]. SEE $a$ NOW."
    assert calls == ["writer", "style"]
    longer = "Arr, naps do help, p<.001 [2]. See $a$ now."
    assert write("Talk like a pirate", longer) == longer
    paper.introduction = "nap " * (TOTAL_WORDS[1] - len(good.split()))
    assert write("Talk like a pirate", longer, good) == good, "the paper has no room for the longer one"
    paper.introduction = ""
    paper.absurdity, expected_style = "unhinged", ABSURDITY["unhinged"]
    assert write("", good) == good
    assert calls == ["writer", "style"]


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("Score: 7/10\nAccept.\nNice.\nVery.", (7, "Accept.", "Nice.\nVery.")),
        ("**Score:** 10 / 10 - Accept.\nNice.", (10, "Accept.", "Nice.")),
        ("Score: 6.5/10\nJust comments", (6, "", "Just comments")),
        ("Score: 42/10\nAccept.\nNice.", (None, "Accept.", "Nice.")),
        ("Reject.\nNo score here.", (None, "Reject.", "No score here.")),
    ],
)
def test_reads_the_score(monkeypatch: pytest.MonkeyPatch, reply: str, expected: tuple[int | None, str, str]) -> None:
    class Reviewer:
        async def run(self, _: str) -> SimpleNamespace:
            return SimpleNamespace(text=reply)

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "REVIEWERS", [Reviewer()])
    assert asyncio.run(module.review_paper("strict", Paper(topic="Clouds"))) == expected


def test_reviewers_accept_a_translated_section(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: list[str] = []

    class Reviewer:
        async def run(self, prompt: str) -> SimpleNamespace:
            prompts.append(prompt)
            return SimpleNamespace(text="Score: 6/10\nFine.\nNice.")

    module = import_module("workflows.paper_pipeline")
    monkeypatch.setattr(module, "REVIEWERS", [Reviewer()])
    chinese = "\u96f2\u6703\u9577\u5927"
    for abstract in ("Clouds grow.", chinese):
        asyncio.run(module.review_paper("strict", Paper(topic="Clouds", abstract=abstract)))
    assert ["never its language" in prompt for prompt in prompts] == [False, True]
    assert chinese in prompts[1], "the characters themselves, not their escapes"


def test_an_export_nobody_waits_for_leaves_no_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = import_module("workflows.paper_pipeline")
    started, go_on = threading.Event(), threading.Event()
    docx, pdf = tmp_path / "a.docx", tmp_path / "a.pdf"

    def slow_export(paper: Paper) -> tuple[str, str]:
        started.set()
        go_on.wait(5)
        docx.write_text("docx")
        pdf.write_text("pdf")
        return str(docx), str(pdf)

    async def no_report(*_: object) -> None:
        pass

    monkeypatch.setattr(module, "check_paper", lambda paper: [])
    monkeypatch.setattr(module, "report", no_report)
    monkeypatch.setattr(module, "export_paper", slow_export)

    @workflow(name="export_only")
    async def export_only(paper: Paper, ctx: RunContext) -> tuple[str, str]:
        paths: tuple[str, str] = await module.export_approved_paper(paper)
        return paths

    pipeline = export_only.build()

    async def scenario() -> None:
        async def consume() -> None:
            async for _ in pipeline.run(Paper(topic="x"), stream=True):
                pass

        task = asyncio.create_task(consume())
        await asyncio.to_thread(started.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        go_on.set()
        for _ in range(100):
            await asyncio.sleep(0.01)
            if pdf.exists():
                break
        await asyncio.sleep(0.05)
        assert not docx.exists()
        assert not pdf.exists()

    asyncio.run(scenario())
    assert started.is_set()
