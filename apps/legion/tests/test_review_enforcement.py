import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.agents.roles.orchestrator import review_enforcement as review
from src.providers.base_provider import ChatCancelled, ChatResult, ToolCallRecord
from src.providers.decision.contract import DecisionError


def test_classifier_understands_decision_and_preserves_uncertainty(monkeypatch):
    monkeypatch.setattr(review.router_list, "router_models", lambda: ("local",))
    monkeypatch.setattr(review.strategy, "ask_choice", lambda *a, **k: SimpleNamespace(choice="review", confidence=90))
    assert asyncio.run(review.requested("Have someone else assess this", [])) is True
    monkeypatch.setattr(review.strategy, "ask_choice", lambda *a, **k: (_ for _ in ()).throw(DecisionError("unavailable")))
    assert asyncio.run(review.requested("Have someone else assess this", [])) is None


def test_classifier_removes_attachments_and_keeps_question_ends(monkeypatch):
    monkeypatch.setattr(review.settings, "settings", lambda: SimpleNamespace(max_input_chars=100, timeout_seconds=3,
                                                                       auto_route=SimpleNamespace(min_confidence=60)))
    monkeypatch.setattr(review.router_list, "router_models", lambda: ("local",))
    seen = []
    def choose(subject, *args, **kwargs):
        seen.append(subject)
        return SimpleNamespace(choice="review", confidence=90)
    monkeypatch.setattr(review.strategy, "ask_choice", choose)
    question = 'START ' + ('x' * 200) + ' [[ATTACHMENT filename="f" chars="3" truncated="false"]]SECRET[[/ATTACHMENT]] END'
    assert asyncio.run(review.requested(question, [])) is True
    assert len(seen[0]) <= 100 and "START" in seen[0] and "END" in seen[0] and "SECRET" not in seen[0]


def test_only_successful_reviewer_with_prior_result_counts():
    worker = ToolCallRecord("delegate_to_agent", {"agent_id": "analyst"}, "total is 123")
    reviewer = ToolCallRecord("delegate_to_agent", {"agent_id": "reviewer", "question": "Check total is 123"}, "correct")
    result = ChatResult(response="final", tool_calls=[worker, reviewer])
    assert review.already_reviewed(result)
    reviewer.ok = False
    assert not review.already_reviewed(result)
    reviewer.ok = True
    reviewer.arguments["question"] = "Check this"
    assert not review.already_reviewed(result)


def test_review_runs_after_draft_and_emits_step(monkeypatch):
    monkeypatch.setattr(review.agent_routing, "roster_for", AsyncMock(return_value=[SimpleNamespace(id="reviewer")]))
    monkeypatch.setattr(review.approvals, "review", AsyncMock(return_value=None))
    calls, events = [], []
    def dispatch(args, depth):
        calls.append(args)
        return "The total is incorrect."
    monkeypatch.setattr(review.delegation, "dispatch", dispatch)
    async def event(value):
        events.append(value)
    result = asyncio.run(review.finish("Have someone check the total", [], "Total: 4", event, None, 0))
    assert calls[0]["agent_id"] == "reviewer" and "Total: 4" in calls[0]["question"]
    assert result.endswith("The total is incorrect.")
    assert [event["type"] for event in events] == ["step_start", "step_end"]
    assert events[-1]["ok"] is True


@pytest.mark.parametrize("failure", ["unavailable", "denied", "error"])
def test_failed_review_is_not_reported_as_completed(monkeypatch, failure):
    roster = [] if failure == "unavailable" else [SimpleNamespace(id="reviewer")]
    monkeypatch.setattr(review.agent_routing, "roster_for", AsyncMock(return_value=roster))
    monkeypatch.setattr(review.approvals, "review", AsyncMock(return_value="denied" if failure == "denied" else None))
    def dispatch(*args):
        raise RuntimeError("private data")
    monkeypatch.setattr(review.delegation, "dispatch", dispatch)
    result = asyncio.run(review.finish("request", [], "draft", None, None, 0))
    assert "Independent review was not completed" in result and "private data" not in result


def test_cancellation_stops_review(monkeypatch):
    monkeypatch.setattr(review.cancellation, "is_cancelled", lambda _: True)
    with pytest.raises(ChatCancelled):
        asyncio.run(review.finish("request", [], "draft", None, "request-id", 0))
