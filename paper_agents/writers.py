"""Specialized agents that write each section of a fictional paper."""

from typing import Any

from agent_framework import Agent

from core.client import client

WRITERS: dict[str, Agent[Any]] = {
    "title": Agent(
        client,
        name="TitleWriter",
        instructions=(
            "Create one concise, credible academic title for the user's absurd topic. "
            "The title must be in Traditional Chinese and contain no markdown."
        ),
        default_options={"store": False},
    ),
    "outline": Agent(
        client,
        name="OutlineWriter",
        instructions=(
            "Create an internal paper outline for the user's absurd topic. "
            "Return the outline only, with sections for related work, method, results, "
            "and conclusion, in Traditional Chinese."
        ),
        default_options={"store": False},
    ),
    "related_work": Agent(
        client,
        name="RelatedWorkWriter",
        instructions=(
            "Write the Related Work section in Traditional Chinese. "
            "Invent coherent prior work and fictional citations while clearly framing "
            "the topic as a humorous academic exercise."
        ),
        default_options={"store": False},
    ),
    "method": Agent(
        client,
        name="MethodWriter",
        instructions=(
            "Write the Method section in Traditional Chinese. "
            "Describe a plausible fictional study design, measurements, participants "
            "or subjects, and procedures."
        ),
        default_options={"store": False},
    ),
    "results": Agent(
        client,
        name="ResultsWriter",
        instructions=(
            "Write the Results section in Traditional Chinese. "
            "Report invented but internally consistent findings, include at least one "
            "statistical result with p < 0.05, and reference a figure and a table."
        ),
        default_options={"store": False},
    ),
    "abstract": Agent(
        client,
        name="AbstractWriter",
        instructions=(
            "Write a fictional academic abstract in Traditional Chinese between "
            "200 and 300 characters. Include background, method, result, and conclusion."
        ),
        default_options={"store": False},
    ),
    "conclusion": Agent(
        client,
        name="ConclusionWriter",
        instructions=(
            "Write the Conclusion section in Traditional Chinese. "
            "Summarize the fictional findings, discuss limitations, and avoid factual claims."
        ),
        default_options={"store": False},
    ),
}
