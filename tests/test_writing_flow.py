import asyncio
from contextvars import ContextVar
from typing import Any

from agent_framework import RunContext, workflow

from core.paper import Paper
from core.progress import listener
from workflows.writing_flow import writing_flow

BODY = ("introduction", "related_work", "method", "results")


state = ContextVar[tuple[list[str], list[str], asyncio.Event, asyncio.Event]]("state")


async def fake_writer(name: str, paper: Paper) -> str:
    started, finished, ready, results_done = state.get()
    started.append(name)
    assert paper.outline == "Approved outline"
    if name in BODY:
        # A sequential implementation cannot reach the fourth writer.
        if len(started) == len(BODY):
            ready.set()
        await ready.wait()
        if name == "results":
            results_done.set()
        else:
            await results_done.wait()
    else:
        assert all(getattr(paper, section) == f"Text for {section}" for section in BODY)
        if name == "conclusion":
            assert paper.abstract == "Text for abstract"
    finished.append(name)
    return f"Text for {name}"


@workflow(name="writing_test")
async def flow(paper: Paper, ctx: RunContext) -> Paper:
    draft = await writing_flow(paper, fake_writer)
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
        assert set(started[:4]) == set(BODY)
        assert finished[0] == "results"
        assert finished[4:] == ["abstract", "conclusion"]
        assert len(started) == len(finished) == 6
        for name in (*BODY, "abstract", "conclusion"):
            assert getattr(draft, name) == f"Text for {name}"
            states = [data["state"] for event, data in events if event == "agent" and data["agent"] == name]
            assert states == ["running", "done"]
        assert events == before_resume
        assert events[0] == ("stage", {"stage": "writing", "state": "running"})
        assert events[-2] == ("paper", draft.to_dict())
        assert events[-1] == ("stage", {"stage": "writing", "state": "done"})

    asyncio.run(run())
