"""Reviewer agents that evaluate fictional paper quality."""

from typing import Any

from agent_framework import Agent

from core.client import client

REVIEWERS: list[Agent[Any]] = [
    Agent(
        client,
        name="StrictReviewer",
        instructions=(
            "Review the paper strictly for internal consistency, unsupported claims, "
            "missing structure, and fiction that is presented too casually. "
            "Respond with concise reviewer comments."
        ),
        default_options={"store": False},
    ),
    Agent(
        client,
        name="StatisticsReviewer",
        instructions=(
            "Review numerical and statistical claims for internal consistency. "
            "Check that p < 0.05 is reported where relevant and identify contradictions."
        ),
        default_options={"store": False},
    ),
    Agent(
        client,
        name="AcademicToneReviewer",
        instructions=(
            "Review the paper for academic tone, clarity, and appropriate formatting. "
            "Flag awkward wording and sections that do not match their intended purpose."
        ),
        default_options={"store": False},
    ),
]
