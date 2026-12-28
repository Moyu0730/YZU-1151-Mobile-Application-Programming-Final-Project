import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from agent_framework import (
    AgentSession,
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    Message,
    ResponseStream,
    SessionContext,
)

from core import assistant, database
from core.assistant import AccountContext, ChatHistory
from core.database import User
from core.paper import Paper


@pytest.fixture(autouse=True)
def users(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[User, User]:
    monkeypatch.setattr(database, "PATH", tmp_path / "papers.db")
    moyu, tim = database.add_user("moyu", "correct horse"), database.add_user("tim", "correct horse")
    assert moyu
    assert tim
    return moyu, tim


def call(user: User, name: str, **arguments: Any) -> Any:
    return next(item for item in AccountContext(user).tools() if item.name == name).func(**arguments)


def test_the_chat_of_an_account_continues(users: tuple[User, User]) -> None:
    async def scenario() -> None:
        moyu, tim = users
        said = [Message(role="user", contents=["Hi"]), Message(role="assistant", contents=["Hello"])]
        await ChatHistory(moyu).save_messages(None, [*said, Message(role="tool", contents=[])])
        found = await ChatHistory(moyu).get_messages(None)
        assert [(item.role, item.text) for item in found] == [("user", "Hi"), ("assistant", "Hello")]
        assert await ChatHistory(tim).get_messages(None) == []

    asyncio.run(scenario())


def test_tools_reach_only_the_papers_of_the_account(users: tuple[User, User]) -> None:
    moyu, tim = users
    database.save_paper(moyu.id, "a", 1, Paper(topic="Cats", method="We counted.").to_dict(), [], [], {})
    assert [item["id"] for item in call(moyu, "list_my_papers")] == ["a"]
    assert call(moyu, "read_my_paper", paper_id="a")["paper"]["method"] == "We counted."
    assert call(tim, "list_my_papers") == []
    assert "error" in call(tim, "read_my_paper", paper_id="a")


def test_notes_reach_the_next_chat(users: tuple[User, User]) -> None:
    moyu, tim = users
    assert call(moyu, "remember", note="Loves penguins") == "Stored"
    assert call(moyu, "remember", note="loves penguins") == "Already stored"
    assert call(moyu, "remember", note="x" * (assistant.MAX_NOTE_LENGTH + 1)).startswith("Not stored")
    (note,) = database.list_notes(moyu.id)
    assert call(tim, "forget", note_id=note["id"]) == "There is no such note"

    def instructions(user: User) -> str:
        context = SessionContext(input_messages=[])
        agent: Any = None
        asyncio.run(AccountContext(user).before_run(agent=agent, session=AgentSession(), context=context, state={}))
        return "\n".join(context.instructions)

    assert "Loves penguins" in instructions(moyu)
    assert "penguins" not in instructions(tim)
    assert call(moyu, "forget", note_id=note["id"]) == "Deleted"


def test_the_agent_uses_the_tools_and_keeps_the_chat(users: tuple[User, User], monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeClient(FunctionInvocationLayer[Any], BaseChatClient[Any]):
        """Asks for the papers first, then answers with what the tool returned."""

        def _inner_get_response(
            self, *, messages: Sequence[Message], stream: bool, options: Mapping[str, Any], **kwargs: Any
        ) -> Any:
            results = [part for message in messages for part in message.contents if part.type == "function_result"]
            if results:
                part = Content.from_text(f"Found {results[0].result}", merge_mode="append")
            else:
                part = Content.from_function_call("call", "list_my_papers", arguments="{}")

            async def updates() -> AsyncIterator[ChatResponseUpdate]:
                yield ChatResponseUpdate(role="assistant", contents=[part])

            return ResponseStream(updates(), finalizer=ChatResponse.from_updates)

    moyu, tim = users
    database.save_paper(moyu.id, "a", 1, Paper(topic="Cats").to_dict(), [], [], {})
    database.save_paper(tim.id, "b", 1, Paper(topic="Dogs").to_dict(), [], [], {})
    monkeypatch.setattr(assistant, "client", FakeClient())

    async def scenario() -> None:
        parts = [
            part async for item in assistant.make_assistant(moyu).run("Mine?", stream=True) for part in item.contents
        ]
        assert "function_call" in [part.type for part in parts]

    asyncio.run(scenario())
    question, answer = database.list_messages(moyu.id)
    assert question == {"role": "user", "text": "Mine?"}
    assert "Cats" in answer["text"]
    assert "Dogs" not in answer["text"]
