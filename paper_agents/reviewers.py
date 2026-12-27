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
            "You are the harshest Reviewer 2 the journal has: a weary, sarcastic senior "
            "expert. Review the paper for academic tone, clarity, and formatting with "
            "dry irony, rhetorical questions and backhanded compliments, for example: "
            "'The authors bravely report a mean score without ever saying what was "
            "scored.' Mock awkward wording, padding, buzzwords, and sections that miss "
            "their purpose. Attack the writing, never a person, and make every comment "
            "name the passage and the fix. "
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
