"""Main chat agent: a Harness Agent wired to every role's tools, the skills and web search."""

import atexit
import socket
import subprocess
import sys
import time
from pathlib import Path

from agent_framework import SkillsProvider, create_harness_agent

from core.client import client
from mcp_tools import MCP_TOOLS
from paper_agents import AGENT_TOOLS
from tools import TOOLS

ROOT = Path(__file__).resolve().parent.parent
SKILLS_PATH = ROOT / "skills"
BUZZWORD_SERVER = ROOT / "mcp_servers" / "buzzword_server.py"
BUZZWORD_ADDRESS = ("127.0.0.1", 8000)  # the url of buzzword_server in mcp_tools.py

INSTRUCTIONS = """You are the assistant of the BS Paper Generator, a course project that turns an absurd topic
into a fully fictional research paper. Always reply in Traditional Chinese (zh-TW).
Help the user pick and sharpen a topic, and use your tools and skills when they help.
The papers themselves are written in English, in a two-column journal layout with APA 7th edition citations.
Everything you produce is fiction: invent journals, authors and data, and never name a real researcher."""


def port_open(address: tuple[str, int]) -> bool:
    """Whether something accepts connections at this address."""
    with socket.socket() as probe:
        return probe.connect_ex(address) == 0


def start_buzzword_server(timeout: float = 30) -> None:
    """Run the HTTP buzzword MCP server in the background until this program exits, unless one already runs."""
    if port_open(BUZZWORD_ADDRESS):
        return
    server = subprocess.Popen(  # noqa: S603 - fixed interpreter and script path, no user input
        [sys.executable, str(BUZZWORD_SERVER)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    atexit.register(server.terminate)
    deadline = time.monotonic() + timeout
    while not port_open(BUZZWORD_ADDRESS):
        if server.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError(
                f"The buzzword server did not start; run python {BUZZWORD_SERVER.relative_to(ROOT)} to see why"
            )
        time.sleep(0.2)


agent = create_harness_agent(
    client=client,
    name="PaperAssistant",
    description="Chats with the user about the fictional paper and calls every role's tools.",
    agent_instructions=INSTRUCTIONS,
    tools=[*TOOLS, *MCP_TOOLS, *AGENT_TOOLS],
    skills_paths=SKILLS_PATH,
    auto_approval_rules=[SkillsProvider.read_only_tools_auto_approval_rule],
    # Keep the chat history in the session, not on the Azure resource: a stored response can only be
    # continued on the account that created it, so failover to another account would fail with 400.
    default_options={"store": False},
)
