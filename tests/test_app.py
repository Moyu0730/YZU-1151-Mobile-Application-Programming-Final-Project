import asyncio
from collections.abc import AsyncIterator
from typing import Any

from agent_framework import AgentResponseUpdate, AgentSession, Content, Message

from app import ask_approval, reply


def approval_request() -> Content:
    call = Content.from_function_call(call_id="call-1", name="write_file", arguments='{"path": "a.txt"}')
    return Content.from_function_approval_request(id="request-1", function_call=call)


class FakeResponse:
    def __init__(self, user_input_requests: list[Content]) -> None:
        self.user_input_requests = user_input_requests


class FakeStream:
    def __init__(self, text: str, requests: list[Content]) -> None:
        self.text, self.requests = text, requests

    async def __aiter__(self) -> AsyncIterator[AgentResponseUpdate]:
        for part in self.text:
            yield AgentResponseUpdate(contents=[Content.from_text(part, merge_mode="append")])
        yield AgentResponseUpdate(contents=[Content.from_text(self.text, merge_mode="replace")])

    async def get_final_response(self) -> FakeResponse:
        return FakeResponse(self.requests)


class FakeAgent:
    """Asks for one approval on the first run, then answers."""

    def __init__(self) -> None:
        self.messages: list[Any] = []

    def run(self, message: Any, *, stream: bool, session: AgentSession) -> FakeStream:
        self.messages.append(message)
        return FakeStream("", [approval_request()]) if len(self.messages) == 1 else FakeStream("done", [])


def test_ask_approval_yes_and_no(monkeypatch: Any) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "y")
    assert ask_approval(approval_request()).approved is True
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert ask_approval(approval_request()).approved is False


def test_reply_sends_approval_and_continues(monkeypatch: Any, capsys: Any) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    agent = FakeAgent()
    asyncio.run(reply(agent, AgentSession(), "hello"))  # type: ignore[arg-type]
    assert agent.messages[0] == "hello"
    second = agent.messages[1]
    assert isinstance(second, Message)
    assert second.contents[0].approved is True
    assert capsys.readouterr().out.count("done") == 1
