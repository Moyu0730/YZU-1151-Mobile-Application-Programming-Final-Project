"""Specialized agents that write each section of a fictional paper."""

from typing import Any

from agent_framework import Agent

from core.client import client
from mcp_tools import MCP_TOOLS
from tools.image_input import read_image

FAKE_JOURNAL_SERVER = next(tool for tool in MCP_TOOLS if tool.name == "fake_journal_server")

WRITERS: dict[str, Agent[Any]] = {
    "title": Agent(
        client,
        name="TitleWriter",
        instructions=(
            "Create one concise, credible academic title for the user's absurd topic. "
            "The title must be in Title Case and contain no markdown. "
            "Return the title only."
        ),
        default_options={"store": False},
    ),
    "outline": Agent(
        client,
        name="OutlineWriter",
        instructions=(
            "Create an internal paper outline for the user's absurd topic. "
            "Return the outline only, with sections for introduction, related work, "
            "method, results, abstract, and conclusion, in English."
        ),
        default_options={"store": False},
    ),
    "introduction": Agent(
        client,
        name="IntroductionWriter",
        instructions=(
            "Write the Introduction section in English. Introduce the absurd topic, "
            "explain why it is worth studying, and state the research question and "
            "the structure of the paper. Return only the section text, no heading, "
            "no markdown."
        ),
        default_options={"store": False},
    ),
    "related_work": Agent(
        client,
        name="RelatedWorkWriter",
        instructions=(
            "Write the Related Work section in English. Invent coherent prior work "
            "and fictional citations while clearly framing the topic as a humorous "
            "academic exercise. Cite every reference of the paper at least once, "
            "in APA form. Return only the section text, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "method": Agent(
        client,
        name="MethodWriter",
        instructions=(
            "Write the Method section in English. Describe a plausible fictional "
            "study design, measurements, participants or subjects, and procedures. "
            "Describe the steps given in the prompt in order and refer to Figure 1. "
            "Return only the section text, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "results": Agent(
        client,
        name="ResultsWriter",
        instructions=(
            "Write the Results section in English. Report the statistics given in "
            "the prompt exactly, with statistical symbols in italics and p values "
            "without a leading zero (p < .05). Refer to the table and figure labels "
            "given in the prompt. Return only the section text, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "abstract": Agent(
        client,
        name="AbstractWriter",
        instructions=(
            "Write a fictional academic abstract in English of 150 to 250 words. "
            "Include background, method, result, and conclusion. "
            "Return the abstract only, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "conclusion": Agent(
        client,
        name="ConclusionWriter",
        instructions=(
            "Write the Conclusion section in English. Summarize the fictional "
            "findings, discuss limitations, and avoid factual claims. "
            "Return only the section text, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
}

METADATA_WRITER: Agent[Any] = Agent(
    client,
    name="MetadataWriter",
    instructions=(
        "Reply with one JSON object and nothing else, no code fences. The object has "
        "five fields: authors, keywords, references, method_steps, and figure_captions. "
        "authors is a list of 2 to 4 fictional people, each with a name in Given "
        "Surname form and a fictional affiliation, using 1 to 3 fictional affiliations "
        "in total. keywords is a list of 3 to 5 keywords, lowercase except proper nouns. "
        "references is a list of 3 to 6 fictional articles, each with authors as "
        "Surname, F., a title in sentence case, a journal from list_fake_journals or "
        "invented in Title Case, a year, a volume, an issue, and pages as first-last. "
        "method_steps is a list of 3 to 6 steps of the study procedure in order, each "
        "a short imperative sentence of at most 12 words that fits the table's two "
        "groups; these steps are drawn as the Method flowchart. figure_captions is a "
        "list with one caption per uploaded figure, in order, in Title Case, written "
        "after looking at each figure with read_image; use an empty list when there is "
        "no uploaded figure. Use read_image to look at each uploaded figure before "
        "writing its caption. Use list_fake_journals to pick fictional journals and "
        "authors for the references. Never name a real researcher or a real journal."
    ),
    tools=[read_image, FAKE_JOURNAL_SERVER],
    default_options={"store": False},
)
