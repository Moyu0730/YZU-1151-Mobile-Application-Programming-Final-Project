"""Save and load a multi-turn agent session as JSON, so a chat can continue after a restart."""

import json
from pathlib import Path

from agent_framework import AgentSession, SupportsAgentRun

SESSION_PATH = Path("session.json")


def save_session(session: AgentSession, path: Path = SESSION_PATH) -> None:
    path.write_text(json.dumps(session.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


def load_session(agent: SupportsAgentRun, path: Path = SESSION_PATH) -> AgentSession:
    """Return the saved session, or a new one from the agent when nothing is saved yet."""
    if not path.exists():
        return agent.create_session()
    return AgentSession.from_dict(json.loads(path.read_text(encoding="utf-8")))
