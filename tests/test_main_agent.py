import mcp_tools
from core.main_agent import BUZZWORD_ADDRESS, agent, port_open, start_buzzword_server


def test_agent_is_created() -> None:
    assert agent.name == "PaperAssistant"


def test_history_stays_in_the_session_for_failover() -> None:
    assert agent.default_options.get("store") is False


def test_buzzword_address_matches_mcp_tools() -> None:
    host, port = BUZZWORD_ADDRESS
    urls = [getattr(tool, "url", "") for tool in mcp_tools.MCP_TOOLS if tool.name == "buzzword_server"]
    assert urls == [f"http://{host}:{port}/mcp"]


def test_buzzword_server_starts_once() -> None:
    start_buzzword_server()
    assert port_open(BUZZWORD_ADDRESS)
    start_buzzword_server()  # already running: returns without a second server fighting for the port
