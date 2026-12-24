import asyncio
from typing import Any

import pytest
from agent_framework import RunContext, workflow

from core.paper import MAX_RETRY, Paper
from core.progress import listener
from workflows.outline_flow import outline_flow


async def fake_writer(section: str, paper: Paper, feedback: str) -> str:
    if section == "title":
        return f"Research on {paper.topic}"
    assert section == "outline"
    assert paper.title == "Research on Clouds"
    if paper.outline:
        return f"{paper.outline} | {feedback}"
    return "Introduction, Method, Results"


@workflow(name="outline_test")
async def flow(paper: Paper, ctx: RunContext) -> Paper:
    return await outline_flow(paper, fake_writer, ctx)


@pytest.mark.parametrize("revisions", [0, 1, MAX_RETRY, MAX_RETRY + 1])
def test_outline_review(revisions: int) -> None:
    async def run() -> None:
        events: list[tuple[str, dict[str, Any]]] = []
        listener.set(lambda event, data: events.append((event, data)))
        original = Paper(topic="Clouds")
        pipeline = flow.build()
        stream = pipeline.run(original, stream=True)
        expected = "Introduction, Method, Results"
        async with asyncio.timeout(5):
            for attempt in range(min(revisions, MAX_RETRY) + 1):
                batch = [event async for event in stream]
                requests = [event for event in batch if event.type == "request_info"]
                assert len(requests) == 1
                assert requests[0].data == {"kind": "outline", "reviews": []}
                assert not any(event.type == "output" for event in batch)
                assert events[-1] == ("stage", {"stage": "outline", "state": "review"})
                preview = events[-2][1]
                assert events[-2][0] == "paper"
                assert preview["title"] == "Research on Clouds"
                assert preview["outline"] == expected
                assert preview["retries"].get("outline", 0) == attempt
                request_id = requests[0].request_id
                assert request_id
                answer = {"action": "approve"}
                if attempt < revisions:
                    feedback = f"Add experiment {attempt + 1}"
                    expected += f" | {feedback}"
                    answer = {"action": "redo", "section": "outline", "feedback": feedback}
                stream = pipeline.run(responses={request_id: answer}, stream=True)

            if revisions > MAX_RETRY:
                with pytest.raises(ValueError, match="Outline retry limit"):
                    async for _ in stream:
                        pass
            else:
                outputs = [event.data async for event in stream if event.type == "output"]
                assert len(outputs) == 1
                assert outputs[0].to_dict() == preview
                assert events[-1] == ("stage", {"stage": "outline", "state": "done"})

        assert original == Paper(topic="Clouds")
        assert [data["agent"] for event, data in events if event == "agent" and data["state"] == "running"] == [
            "title",
            *(["outline"] * (min(revisions, MAX_RETRY) + 1)),
        ]
        assert sum(event == "paper" for event, _ in events) == min(revisions, MAX_RETRY) + 1

    asyncio.run(run())
