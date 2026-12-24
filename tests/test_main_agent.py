import sys
from pathlib import Path

import pytest

import mcp_tools
from core.main_agent import BUZZWORD_ADDRESS, ROOT, agent, load_tools, port_open, start_buzzword_server


def test_agent_is_created() -> None:
    assert agent.name == "PaperAssistant"


def test_history_stays_in_the_session_for_failover() -> None:
    assert agent.default_options.get("store") is False


def test_missing_module_gives_no_tools() -> None:
    assert load_tools("no_such_module_for_test", "TOOLS") == []


def test_folder_without_init_gives_no_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "empty_folder_for_test").mkdir()
    monkeypatch.syspath_prepend(str(tmp_path))
    assert load_tools("empty_folder_for_test", "TOOLS") == []


def test_package_outside_project_gives_no_tools() -> None:
    assert load_tools("pytest", "TOOLS") == []


def test_project_module_gives_its_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    name = "core.main_agent"
    monkeypatch.setattr(sys.modules[name], "FAKE_TOOLS", ["a", "b"], raising=False)
    assert load_tools(name, "FAKE_TOOLS") == ["a", "b"]
    assert Path(sys.modules[name].__file__ or "").is_relative_to(ROOT)


def test_buzzword_address_matches_mcp_tools() -> None:
    host, port = BUZZWORD_ADDRESS
    urls = [getattr(tool, "url", "") for tool in mcp_tools.MCP_TOOLS if tool.name == "buzzword_server"]
    assert urls == [f"http://{host}:{port}/mcp"]


def test_buzzword_server_starts_once() -> None:
    start_buzzword_server()
    assert port_open(BUZZWORD_ADDRESS)
    start_buzzword_server()  # already running: returns without a second server fighting for the port
