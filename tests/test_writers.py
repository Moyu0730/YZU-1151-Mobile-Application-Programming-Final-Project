from agent_framework import Agent, FunctionTool

from core.paper import SECTIONS
from paper_agents import AGENT_TOOLS, METADATA_WRITER, REVIEWERS, WRITERS
from paper_agents.writers import SERIOUS

EXPECTED_WRITERS = {
    "title": "TitleWriter",
    "outline": "OutlineWriter",
    "introduction": "IntroductionWriter",
    "related_work": "RelatedWorkWriter",
    "method": "MethodWriter",
    "results": "ResultsWriter",
    "abstract": "AbstractWriter",
    "conclusion": "ConclusionWriter",
}


def test_writers_cover_all_sections() -> None:
    assert set(WRITERS) == set(SECTIONS)


def test_writers_are_agents() -> None:
    assert len(WRITERS) == 8
    assert all(isinstance(writer, Agent) for writer in WRITERS.values())


def test_writer_names_match_sections() -> None:
    assert {key: writer.name for key, writer in WRITERS.items()} == EXPECTED_WRITERS


def test_writer_names_follow_convention() -> None:
    for writer in WRITERS.values():
        assert writer.name
        assert writer.name.endswith("Writer")
        assert writer.name[0].isupper()


def test_metadata_writer() -> None:
    assert isinstance(METADATA_WRITER, Agent)
    assert METADATA_WRITER.name == "MetadataWriter"
    assert METADATA_WRITER.default_options.get("store") is False


def test_metadata_writer_is_not_an_agent_tool() -> None:
    assert all(tool.name != "ask_metadatawriter" for tool in AGENT_TOOLS)


def test_agent_tools_cover_all_agents() -> None:
    assert len(AGENT_TOOLS) == len(WRITERS) + len(REVIEWERS)
    assert all(isinstance(tool, FunctionTool) for tool in AGENT_TOOLS)
    expected = {f"ask_{agent.name.lower()}" for agent in [*WRITERS.values(), *REVIEWERS] if agent.name is not None}
    assert {tool.name for tool in AGENT_TOOLS} == expected


def test_body_writers_keep_a_serious_voice() -> None:
    for section in ["introduction", "related_work", "method", "results", "abstract", "conclusion"]:
        instructions = str(WRITERS[section].default_options.get("instructions"))
        assert SERIOUS in instructions, section
        assert "humorous academic exercise" not in instructions
    results = str(WRITERS["results"].default_options.get("instructions"))
    assert "plain text" in results
    assert "in italics" not in results
