"""Checks every role's module against README "Module Interfaces"; a module not merged yet is skipped."""

import importlib
import inspect
from types import ModuleType

import pytest
from agent_framework import Agent, FunctionalWorkflow, FunctionTool, MCPStdioTool, MCPStreamableHTTPTool, Workflow

from core.main_agent import is_merged
from core.paper import SECTIONS, Paper


def merged(module: str) -> ModuleType:
    if not is_merged(module):
        pytest.skip(f"{module} is not merged yet")
    return importlib.import_module(module)


def test_tools() -> None:
    tools = merged("tools").TOOLS
    assert isinstance(tools, list)
    assert all(isinstance(tool, FunctionTool) for tool in tools), "TOOLS must hold @tool functions"


def test_checker() -> None:
    check_paper = merged("tools.checker").check_paper
    assert list(inspect.signature(check_paper).parameters) == ["paper"]
    errors = check_paper(Paper(topic="x"))
    assert isinstance(errors, list)
    assert errors, "a paper with no sections must fail the README Paper Format checks"


def test_exporter() -> None:
    export_paper = merged("tools.exporter").export_paper
    parameters = inspect.signature(export_paper).parameters
    assert list(parameters) == ["paper", "out_dir"]
    assert parameters["out_dir"].default == "output"


def test_chart() -> None:
    draw_chart = merged("tools.chart").draw_chart
    parameters = inspect.signature(draw_chart).parameters
    assert list(parameters) == ["table", "out_dir"]
    assert parameters["out_dir"].default == "output"


def test_mcp_tools() -> None:
    mcp_tools = merged("mcp_tools").MCP_TOOLS
    assert isinstance(mcp_tools, list)
    assert all(isinstance(tool, MCPStreamableHTTPTool | MCPStdioTool) for tool in mcp_tools)


def test_writers() -> None:
    writers = merged("paper_agents").WRITERS
    assert set(writers) == set(SECTIONS), "WRITERS keys must be the SECTIONS names"
    assert all(isinstance(writer, Agent) for writer in writers.values())


def test_reviewers() -> None:
    reviewers = merged("paper_agents").REVIEWERS
    assert len(reviewers) == 3, "strict, savage and off-topic"
    assert all(isinstance(reviewer, Agent) for reviewer in reviewers)


def test_metadata_writer() -> None:
    assert isinstance(merged("paper_agents").METADATA_WRITER, Agent), "README Paper Metadata"


def test_agents_keep_history_local() -> None:
    module = merged("paper_agents")
    for agent in [*module.WRITERS.values(), *module.REVIEWERS, module.METADATA_WRITER]:
        assert agent.default_options.get("store") is False, f"{agent.name}: README Development Rule 11"


def test_agent_tools() -> None:
    agent_tools = merged("paper_agents").AGENT_TOOLS
    assert all(isinstance(tool, FunctionTool) for tool in agent_tools)


def test_workflows() -> None:
    workflows = merged("workflows").WORKFLOWS
    assert all(isinstance(flow, Workflow | FunctionalWorkflow) for flow in workflows), "WORKFLOWS must be built"
    pipelines = [flow for flow in workflows if isinstance(flow, FunctionalWorkflow) and flow.name == "paper_pipeline"]
    assert pipelines, 'WORKFLOWS must include the @workflow(name="paper_pipeline") from README "Add the Web Backend"'
