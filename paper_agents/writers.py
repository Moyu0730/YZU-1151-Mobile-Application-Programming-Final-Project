"""Specialized agents that write each section of a fictional paper."""

from typing import Any

from agent_framework import Agent

from core.client import client
from mcp_tools import MCP_TOOLS
from tools.image_input import read_image

FAKE_JOURNAL_SERVER = next(tool for tool in MCP_TOOLS if tool.name == "fake_journal_server")
# The page header already says the paper is fictional; the text itself reads as a real study.
SERIOUS = "Write in a serious academic voice and never call the study fictional, humorous or invented. "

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
            "method, results, abstract, and conclusion, in English, as plain text without "
            "markdown (the advisor reads it as is): each section name on its own line, "
            "followed by its points on lines that start with a hyphen."
        ),
        default_options={"store": False},
    ),
    "introduction": Agent(
        client,
        name="IntroductionWriter",
        instructions=(
            "Write the Introduction section in English. Introduce the topic, "
            "explain why it is worth studying, and state the research question and "
            "the structure of the paper. " + SERIOUS + "Return only the section text, "
            "no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "related_work": Agent(
        client,
        name="RelatedWorkWriter",
        instructions=(
            "Write the Related Work section in English. Describe coherent prior work "
            "that cites every reference of the paper at least once, in APA form. "
            + SERIOUS
            + "Return only the section text, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "method": Agent(
        client,
        name="MethodWriter",
        instructions=(
            "Write the Method section in English. Describe a plausible study design, "
            "measurements, participants or subjects, and procedures. "
            "Describe the steps given in the prompt in order and refer to Figure 1. "
            + SERIOUS
            + "Return only the section text, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "results": Agent(
        client,
        name="ResultsWriter",
        instructions=(
            "Write the Results section in English. Report the statistics given in "
            "the prompt exactly, as plain text without markdown or Unicode italics "
            "(the exporter sets the italics), and p values without a leading zero "
            "(p < .05). Refer to the table and figure labels given in the prompt. "
            + SERIOUS
            + "Return only the section text, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "abstract": Agent(
        client,
        name="AbstractWriter",
        instructions=(
            "Write an academic abstract in English of 150 to 250 words. "
            "Include background, method, result, and conclusion. "
            + SERIOUS
            + "Return the abstract only, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
    "conclusion": Agent(
        client,
        name="ConclusionWriter",
        instructions=(
            "Write the Conclusion section in English. Summarize the findings, "
            "discuss limitations, and make no claims about the real world. "
            + SERIOUS
            + "Return only the section text, no heading, no markdown."
        ),
        default_options={"store": False},
    ),
}

METADATA_WRITER: Agent[Any] = Agent(
    client,
    name="MetadataWriter",
    instructions=(
        "Reply with one JSON object and nothing else, no code fences. The object has "
        "six fields: authors, keywords, references, measure, method_steps, and "
        "figure_captions. "
        "authors is a list of 2 to 4 fictional people, each with a name in Given "
        "Surname form and a fictional affiliation, using 1 to 3 fictional affiliations "
        "in total. keywords is a list of 3 to 5 keywords, lowercase except proper nouns. "
        "references is a list of 3 to 6 fictional articles, each with authors as "
        "Surname, F., a title in sentence case, a journal from list_fake_journals or "
        "invented in Title Case, a year, a volume, an issue, and pages as first-last. "
        "measure is the outcome score the two groups are compared on, 2 to 5 words in "
        "Title Case ending in Score, such as Laptop Comfort Score; the steps observe it. "
        "method_steps is a list of 3 to 6 steps of the study procedure in order, each "
        "a short imperative sentence of at most 12 words that fits the table's two "
        "groups; these steps are drawn as the Method flowchart. figure_captions is a "
        "list with one caption per uploaded figure, in order, in Title Case; use an "
        "empty list when the paper has no figures. Call read_image only with the path "
        "of a figure in the paper's figures, once per figure, before writing its "
        "caption, and never call it when there are none. Use list_fake_journals to pick fictional journals and "
        "authors for the references. Never name a real researcher or a real journal."
    ),
    tools=[read_image, FAKE_JOURNAL_SERVER],
    default_options={"store": False},
)
