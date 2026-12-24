"""Progress events that the paper pipeline sends to the web page through the backend."""

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from agent_framework import RunContext, WorkflowEvent

PROGRESS = "progress"

# Set by the web backend for the pipeline it runs. MAF holds a functional workflow's events until the
# function ends or pauses for the advisor, so reports go straight to the backend to show up live.
listener: ContextVar[Callable[[str, dict[str, Any]], None] | None] = ContextVar("progress_listener", default=None)


async def report(ctx: RunContext, event: str, data: dict[str, Any]) -> None:
    """Send one SSE event (stage, agent, log, paper or checks) to the web page.

    Call it only inside a @step: when the workflow resumes after an advisor review it runs again
    from the start, and only finished @step calls are skipped, so a report outside one is sent twice.
    """
    if (send := listener.get()) is not None:
        send(event, data)
    else:  # no backend (DevUI, tests): a regular workflow event
        await ctx.add_event(WorkflowEvent(PROGRESS, (event, data)))  # type: ignore[arg-type]
