"""Progress events that the paper pipeline sends to the web page through the backend."""

from typing import Any

from agent_framework import RunContext, WorkflowEvent

PROGRESS = "progress"


async def report(ctx: RunContext, event: str, data: dict[str, Any]) -> None:
    """Send one SSE event (stage, agent, log, paper or checks) to the web page.

    Call it only inside a @step: when the workflow resumes after an advisor review it runs again
    from the start, and only finished @step calls are skipped, so a report outside one is sent twice.
    """
    # A custom event type; MAF's type hint lists only its own types.
    await ctx.add_event(WorkflowEvent(PROGRESS, (event, data)))  # type: ignore[arg-type]
