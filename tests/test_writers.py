from agent_framework import Agent, FunctionTool

from core.paper import SECTIONS
from paper_agents import AGENT_TOOLS, REVIEWERS, WRITERS

EXPECTED_WRITERS = {
    "title": "TitleWriter",
    "outline": "OutlineWriter",
    "related_work": "RelatedWorkWriter",
    "method": "MethodWriter",
    "results": "ResultsWriter",
    "abstract": "AbstractWriter",
    "conclusion": "ConclusionWriter",
}


def test_writers_cover_all_sections() -> None:
    assert set(WRITERS) == set(SECTIONS)


def test_writers_are_agents() -> None:
    assert len(WRITERS) == 7
    assert all(isinstance(writer, Agent) for writer in WRITERS.values())


def test_writer_names_match_sections() -> None:
    assert {key: writer.name for key, writer in WRITERS.items()} == EXPECTED_WRITERS


def test_writer_names_follow_convention() -> None:
    for writer in WRITERS.values():
        assert writer.name
        assert writer.name.endswith("Writer")
        assert writer.name[0].isupper()


def test_agent_tools_cover_all_agents() -> None:
    assert len(AGENT_TOOLS) == len(WRITERS) + len(REVIEWERS)
    assert all(isinstance(tool, FunctionTool) for tool in AGENT_TOOLS)
    expected = {f"ask_{agent.name.lower()}" for agent in [*WRITERS.values(), *REVIEWERS] if agent.name is not None}
    assert {tool.name for tool in AGENT_TOOLS} == expected
