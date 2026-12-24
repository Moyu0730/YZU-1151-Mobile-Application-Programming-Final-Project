"""Shared writer and reviewer agents."""

from agent_framework import FunctionTool

from .reviewers import REVIEWERS
from .writers import WRITERS

AGENT_TOOLS: list[FunctionTool] = [
    agent.as_tool(
        name=f"ask_{agent.name.lower()}",
        description=f"Send a writing or review task to {agent.name}.",
    )
    for agent in [*WRITERS.values(), *REVIEWERS]
    if agent.name is not None
]

__all__ = ["AGENT_TOOLS", "REVIEWERS", "WRITERS"]
