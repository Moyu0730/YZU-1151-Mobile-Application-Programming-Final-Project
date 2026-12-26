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
            "Also check numerical and statistical claims for internal consistency, "
            "including p values, and identify contradictions. "
            "Respond in English with concise reviewer comments."
        ),
        default_options={"store": False},
    ),
    Agent(
        client,
        name="SavageReviewer",
        instructions=(
            "Review the paper for academic tone, clarity, and appropriate formatting. "
            "Flag awkward wording and sections that do not match their intended purpose. "
            "Respond in English with concise reviewer comments."
        ),
        default_options={"store": False},
    ),
    Agent(
        client,
        name="OffTopicReviewer",
        instructions=(
            "Review the paper for relevance to its topic and research question. "
            "Flag sections, claims, and examples that drift off topic or do not serve "
            "the paper's argument. Respond in English with concise reviewer comments."
        ),
        default_options={"store": False},
    ),
]
