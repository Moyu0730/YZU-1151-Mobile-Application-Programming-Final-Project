from pathlib import Path

from agent_framework import AgentSession, Content, Message

from core.session import load_session, save_session


class FakeAgent:
    def create_session(self, *, session_id: str | None = None) -> AgentSession:
        return AgentSession(session_id="new")


def test_load_without_file_creates_new_session(tmp_path: Path) -> None:
    session = load_session(FakeAgent(), tmp_path / "session.json")  # type: ignore[arg-type]
    assert session.session_id == "new"


def test_round_trip_keeps_history(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    session = AgentSession(session_id="chat", service_session_id="response-1")
    session.state["history"] = {"messages": [Message(role="user", contents=[Content.from_text("hello")])]}

    save_session(session, path)
    restored = load_session(FakeAgent(), path)  # type: ignore[arg-type]

    assert restored.session_id == "chat"
    assert restored.service_session_id == "response-1"
    assert restored.state["history"]["messages"][0].text == "hello"
