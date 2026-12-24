"""Main chat agent: a Harness Agent wired to every role's tools, the skills and web search."""

import importlib
import importlib.util
from pathlib import Path
from typing import Any

from agent_framework import SkillsProvider, create_harness_agent

from core.client import client

ROOT = Path(__file__).resolve().parent.parent
SKILLS_PATH = ROOT / "skills"

INSTRUCTIONS = """You are the assistant of the BS Paper Generator, a course project that turns an absurd topic
into a fully fictional research paper. Always reply in Traditional Chinese (zh-TW).
Help the user pick and sharpen a topic, and use your tools and skills when they help.
The papers themselves are written in English, in APA 7th edition format.
Everything you produce is fiction: invent journals, authors and data, and never name a real researcher."""


def is_merged(module: str) -> bool:
    """Whether a teammate's module exists in this repo (not missing, not a bare folder, not a third-party package)."""
    spec = importlib.util.find_spec(module)
    return spec is not None and spec.origin is not None and Path(spec.origin).resolve().is_relative_to(ROOT)


def load_tools(module: str, name: str) -> list[Any]:
    """Return a teammate's tool list, or an empty list while their module is not merged yet."""
    # shortcut: a module not merged yet gives [], remove once tools/, mcp_tools.py and paper_agents/ are on main
    if not is_merged(module):
        return []
    return list(getattr(importlib.import_module(module), name))


agent = create_harness_agent(
    client=client,
    name="PaperAssistant",
    description="Chats with the user about the fictional paper and calls every role's tools.",
    agent_instructions=INSTRUCTIONS,
    tools=[
        *load_tools("tools", "TOOLS"),
        *load_tools("mcp_tools", "MCP_TOOLS"),
        *load_tools("paper_agents", "AGENT_TOOLS"),
    ],
    skills_paths=SKILLS_PATH,
    auto_approval_rules=[SkillsProvider.read_only_tools_auto_approval_rule],
    # Keep the chat history in the session, not on the Azure resource: a stored response can only be
    # continued on the account that created it, so failover to another account would fail with 400.
    default_options={"store": False},
)
