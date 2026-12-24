"""Terminal chat with the main agent: streams each reply and keeps the chat in session.json."""

import asyncio
import contextlib

from agent_framework import AgentSession, Content, Message, SupportsAgentRun

from core.main_agent import agent, start_buzzword_server
from core.session import load_session, save_session

EXIT_WORDS = {"exit", "quit"}


def ask_approval(request: Content) -> Content:
    """Ask the user before a tool that needs approval runs."""
    call = request.function_call
    name = call.name if call else "unknown tool"
    arguments = call.arguments if call else ""
    answer = input(f"Allow {name}({arguments})? [y/N] ")
    return request.to_function_approval_response(answer.strip().lower() in {"y", "yes"})


async def reply(agent: SupportsAgentRun, session: AgentSession, question: str) -> None:
    """Stream the answer to one question, asking for tool approvals until the agent is done."""
    message: str | Message = question
    while True:
        stream = agent.run(message, stream=True, session=session)
        print("Agent: ", end="", flush=True)
        async for update in stream:
            for content in update.contents:
                # The final "replace" part repeats the whole text that the "append" parts already printed.
                if content.type == "text" and content.merge_mode != "replace":
                    print(content.text, end="", flush=True)
        print()
        requests = (await stream.get_final_response()).user_input_requests
        if not requests:
            return
        message = Message(role="user", contents=[ask_approval(request) for request in requests])


async def chat() -> None:
    session = load_session(agent)
    print(f"Chatting with {agent.name}. Type exit to quit; the chat is saved after every answer.")
    async with agent:
        while True:
            try:
                question = (await asyncio.to_thread(input, "You: ")).strip()
            except EOFError:
                return
            if question.lower() in EXIT_WORDS:
                return
            if question:
                await reply(agent, session, question)
                save_session(session)


if __name__ == "__main__":
    start_buzzword_server()
    with contextlib.suppress(KeyboardInterrupt):  # Ctrl+C quits; the chat is already saved
        asyncio.run(chat())
