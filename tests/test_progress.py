import asyncio
from typing import Any

from agent_framework import RunContext, step, workflow

from core.progress import PROGRESS, listener, report


@step
async def work(ctx: RunContext) -> str:
    await report(ctx, "log", {"message": "hello"})
    return "done"


@workflow(name="progress_test")
async def flow(text: str, ctx: RunContext) -> str:
    return await work()


def test_report_goes_to_the_listener_when_the_backend_set_one() -> None:
    received: list[tuple[str, dict[str, Any]]] = []

    async def run() -> list[str]:
        listener.set(lambda event, data: received.append((event, data)))
        return [event.type async for event in flow.build().run("x", stream=True)]

    types = asyncio.run(run())
    assert received == [("log", {"message": "hello"})]
    assert PROGRESS not in types


def test_report_is_a_workflow_event_without_a_listener() -> None:
    async def run() -> list[Any]:
        return [event.data async for event in flow.build().run("x", stream=True) if event.type == PROGRESS]

    assert asyncio.run(run()) == [("log", {"message": "hello"})]
