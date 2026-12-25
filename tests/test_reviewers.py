from agent_framework import Agent

from paper_agents import REVIEWERS

EXPECTED_REVIEWERS = ["StrictReviewer", "StatisticsReviewer", "AcademicToneReviewer"]


def test_reviewers_are_three_agents() -> None:
    assert len(REVIEWERS) == 3
    assert all(isinstance(reviewer, Agent) for reviewer in REVIEWERS)


def test_reviewer_names() -> None:
    assert [reviewer.name for reviewer in REVIEWERS] == EXPECTED_REVIEWERS


def test_reviewer_names_follow_convention() -> None:
    for reviewer in REVIEWERS:
        assert reviewer.name
        assert reviewer.name.endswith("Reviewer")
        assert reviewer.name[0].isupper()


def test_reviewer_names_are_distinct() -> None:
    assert len({reviewer.name for reviewer in REVIEWERS}) == len(REVIEWERS)
