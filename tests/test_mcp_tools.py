from agent_framework import MCPStdioTool, MCPStreamableHTTPTool

from mcp_tools import MCP_TOOLS


def test_transports() -> None:
    assert {tool.name: type(tool) for tool in MCP_TOOLS} == {
        "buzzword_server": MCPStreamableHTTPTool,
        "fake_journal_server": MCPStdioTool,
        "filesystem_server": MCPStdioTool,
        "microsoft_learn": MCPStreamableHTTPTool,
    }
