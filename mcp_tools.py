import sys
from pathlib import Path

from agent_framework import MCPStdioTool, MCPStreamableHTTPTool

SERVERS = Path(__file__).resolve().parent / "mcp_servers"

MCP_TOOLS: list[MCPStreamableHTTPTool | MCPStdioTool] = [
    MCPStreamableHTTPTool(name="buzzword_server", url="http://127.0.0.1:8000/mcp"),
    MCPStdioTool(name="fake_journal_server", command=sys.executable, args=[str(SERVERS / "fake_journal_server.py")]),
    MCPStdioTool(name="filesystem_server", command=sys.executable, args=[str(SERVERS / "filesystem_server.py")]),
    MCPStreamableHTTPTool(name="microsoft_learn", url="https://learn.microsoft.com/api/mcp"),
]
