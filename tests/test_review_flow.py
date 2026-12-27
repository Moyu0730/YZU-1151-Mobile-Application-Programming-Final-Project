import asyncio
from contextvars import ContextVar
from typing import Any

import pytest
from agent_framework import RunContext, workflow

from core.paper import MAX_RETRY, Paper
from core.progress import listener
from workflows.review_flow import review_flow

NAMES = ("strict", "savage", "off_topic")
barriers = ContextVar[dict[int, asyncio.Barrier]]("barriers")
calls = ContextVar[list[str]]("calls")


async def fake_reviewer(name: str, paper: Paper) -> tuple[int | None, str, str]:
    calls.get().append(name)
    # Each round must start all three reviewers before any can finish.
    round_number = sum(paper.retries.values())
    await barriers.get().setdefault(round_number, asyncio.Barrier(3)).wait()
    return (None if name == "strict" else 7), "Reviewed", f"{name}: {paper.method} / {paper.results}"


async def fake_writer(section: str, paper: Paper, feedback: str) -> str:
    calls.get().append(section)
    return f"{getattr(paper, section)} + {feedback}"


@workflow(name="review_test")
async def flow(paper: Paper, ctx: RunContext) -> Paper:
    return await review_flow(paper, fake_reviewer, fake_writer)


@pytest.mark.parametrize(
    "sections",
    [(), ("method",), ("method", "results"), ("method", "results", "method"), ("method",) * (MAX_RETRY + 1)],
)
def test_review_flow(sections: tuple[str, ...]) -> None:
    async def run() -> None:
        barriers.set({})
        calls.set([])
        events: list[tuple[str, dict[str, Any]]] = []
        listener.set(lambda event, data: events.append((event, data)))
        original = Paper(topic="Clouds", introduction="Intro", method="Study", results="Findings")
        expected = Paper.from_dict(original.to_dict())
        pipeline = flow.build()
        stream = pipeline.run(original, stream=True)
        expected_calls: list[str] = []
        async with asyncio.timeout(5):
            for round_number in range(len(sections) + 1):
                batch = [event async for event in stream]
                requests = [event for event in batch if event.type == "request_info"]
                assert len(requests) == 1
                assert not any(event.type == "output" for event in batch)
                expected_calls.extend(NAMES)
                assert calls.get() == expected_calls
                texts = {name: f"{name}: {expected.method} / {expected.results}" for name in NAMES}
                scores = {"strict": None, "savage": 7, "off_topic": 7}
                expected.reviews = {
                    **{name: f"Score: 7/10\n{texts[name]}" for name in NAMES},
                    "strict": texts["strict"],
                }
                assert requests[0].data == {
                    "kind": "review",
                    "reviews": [
                        {"reviewer": name, "score": scores[name], "verdict": "Reviewed", "text": texts[name]}
                        for name in NAMES
                    ],
                }
                assert events[-2:] == [
                    ("paper", expected.to_dict()),
                    ("stage", {"stage": "review", "state": "review"}),
                ]
                request_id = requests[0].request_id
                assert request_id
                if round_number == len(sections):
                    stream = pipeline.run(responses={request_id: {"action": "approve"}}, stream=True)
                    outputs = [event.data async for event in stream if event.type == "output"]
                    assert outputs == [expected]
                    assert events[-1] == ("stage", {"stage": "review", "state": "done"})
                    break

                section = sections[round_number]
                feedback = f"Change {round_number + 1}"
                answer = {"action": "redo", "section": section, "feedback": feedback}
                stream = pipeline.run(responses={request_id: answer}, stream=True)
                if sum(expected.retries.values()) == MAX_RETRY:  # shared by all sections
                    with pytest.raises(ValueError, match="Retry limit reached"):
                        async for _ in stream:
                            pass
                    break
                expected_calls.append(section)
                expected.retries[section] = expected.retries.get(section, 0) + 1
                setattr(expected, section, f"{getattr(expected, section)} + {feedback}")

        assert calls.get() == expected_calls
        assert original == Paper(topic="Clouds", introduction="Intro", method="Study", results="Findings")
        assert sum(event == "paper" for event, _ in events) == round_number + 1
        assert [data["agent"] for event, data in events if event == "agent" and data["state"] == "redo"] == list(
            sections[:round_number]
        )

    asyncio.run(run())
