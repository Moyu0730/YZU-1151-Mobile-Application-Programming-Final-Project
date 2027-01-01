import asyncio
from contextvars import ContextVar
from typing import Any

from agent_framework import RunContext, workflow

from core.paper import Paper
from core.progress import listener
from workflows.writing_flow import writing_flow

PARALLEL = ("introduction", "related_work", "results")
BODY = ("method", *PARALLEL)


state = ContextVar[tuple[list[str], list[str], asyncio.Event, asyncio.Event]]("state")


async def fake_writer(name: str, paper: Paper) -> str:
    started, finished, ready, results_done = state.get()
    started.append(name)
    assert paper.outline == "Approved outline"
    assert paper.keywords == ["clouds"]
    if name in PARALLEL:
        assert paper.method == "Text for method", "they tell about the experiment that the method describes"
        # A sequential implementation cannot reach the third writer.
        if len(started) == len(BODY) + 1:  # after the metadata step
            ready.set()
        await ready.wait()
        if name == "results":
            results_done.set()
        else:
            await results_done.wait()
    elif name != "method":
        assert all(getattr(paper, section) == f"Text for {section}" for section in BODY)
        await asyncio.sleep(0)
        assert {"abstract", "conclusion"} <= set(started), "at the same time"
    finished.append(name)
    return f"Text for {name}"


async def fake_metadata(paper: Paper) -> Paper:
    started = state.get()[0]
    assert not started
    started.append("metadata")
    paper.keywords = ["clouds"]
    return paper


@workflow(name="writing_test")
async def flow(paper: Paper, ctx: RunContext) -> Paper:
    draft = await writing_flow(paper, fake_writer, fake_metadata)
    await ctx.request_info({"kind": "review", "reviews": []}, dict)
    return draft


def test_parallel_writing_then_abstract_and_conclusion() -> None:
    async def run() -> None:
        started: list[str] = []
        finished: list[str] = []
        events: list[tuple[str, dict[str, Any]]] = []
        ready = asyncio.Event()
        results_done = asyncio.Event()

        state.set((started, finished, ready, results_done))
        original = Paper(topic="Cloud gardening", outline="Approved outline")
        pipeline = flow.build()
        listener.set(lambda event, data: events.append((event, data)))
        async with asyncio.timeout(5):
            requests = [
                event.request_id
                async for event in pipeline.run(original, stream=True)
                if event.type == "request_info" and event.request_id
            ]
            assert len(requests) == 1
            before_resume = events.copy()
            outputs = [
                event.data
                async for event in pipeline.run(responses={requests[0]: {"action": "approve"}}, stream=True)
                if event.type == "output"
            ]

        assert len(outputs) == 1
        draft = outputs[0]
        assert isinstance(draft, Paper)
        assert original.introduction == ""
        assert original.keywords == []
        assert started[0] == "metadata"
        assert started[1] == finished[0] == "method"
        assert set(started[2:5]) == set(PARALLEL)
        assert finished[1] == "results"
        assert set(finished[4:]) == {"abstract", "conclusion"}
        assert len(started) == len(finished) + 1 == 7
        assert draft.keywords == ["clouds"]
        assert events[3] == ("paper", draft.to_dict() | dict.fromkeys((*BODY, "abstract", "conclusion"), ""))
        for name in ("metadata", *BODY, "abstract", "conclusion"):
            assert name == "metadata" or getattr(draft, name) == f"Text for {name}"
            states = [data["state"] for event, data in events if event == "agent" and data["agent"] == name]
            assert states == ["running", "done"]
        assert events == before_resume
        assert events[0] == ("stage", {"stage": "writing", "state": "running"})
        assert events[-2] == ("paper", draft.to_dict())
        assert events[-1] == ("stage", {"stage": "writing", "state": "done"})

    asyncio.run(run())
