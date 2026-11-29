import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.agents.roles.orchestrator import review_enforcement as review
from src.providers.base_provider import ChatCancelled, ToolCallRecord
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


def test_a_turn_that_cancelled_itself_on_its_time_budget_keeps_its_stop_notice(monkeypatch):
    monkeypatch.setattr(review.cancellation, "is_cancelled", lambda _: True)
    result = asyncio.run(review.finish("request", [], "time budget notice", None, "request-id", 0, no_answer=True))
    assert result.startswith("time budget notice") and "there is no answer to review" in result


def test_stop_notice_is_not_sent_to_the_reviewer(monkeypatch):
    dispatched = []
    monkeypatch.setattr(review.delegation, "dispatch", lambda *a: dispatched.append(a))
    result = asyncio.run(review.finish("request", [], "stop notice", None, None, 0, no_answer=True))
    assert result.startswith("stop notice") and "there is no answer to review" in result and not dispatched


def test_reviewer_gets_size_limited_specialist_results_only(monkeypatch):
    monkeypatch.setattr(review.agent_routing, "roster_for", AsyncMock(return_value=[SimpleNamespace(id="reviewer")]))
    monkeypatch.setattr(review.approvals, "review", AsyncMock(return_value=None))
    questions = []
    monkeypatch.setattr(review.delegation, "dispatch", lambda args, depth: questions.append(args["question"]) or "ok")
    records = [ToolCallRecord("submit_plan", {}, "FOUND " + "x" * review.MAX_EVIDENCE_CHARS),
               ToolCallRecord("stronghold__tool_brain_read", {}, "PRIVATE NOTE")]
    asyncio.run(review.finish("request", [], "draft", None, None, 0, records=records))
    question = questions[0]
    assert "FOUND" in question and "Truncated:" in question and "PRIVATE NOTE" not in question
    assert len(question) < review.MAX_EVIDENCE_CHARS + 1_000


def test_reviewer_gets_recent_tool_outcomes_without_arguments_or_results(monkeypatch):
    monkeypatch.setattr(review.agent_routing, "roster_for", AsyncMock(return_value=[SimpleNamespace(id="reviewer")]))
    monkeypatch.setattr(review.approvals, "review", AsyncMock(return_value=None))
    dispatch = AsyncMock(return_value="reviewed")
    monkeypatch.setattr(review, "dispatch_with_progress", dispatch)
    records = [
        ToolCallRecord(f"older_tool_{index}", {}, "", ok=True)
        for index in range(review.MAX_OTHER_TOOL_CALLS)
    ] + [
        ToolCallRecord("stronghold__tool_skill_propose", {"text": "PRIVATE PROPOSAL"}, "PRIVATE RECEIPT", ok=True),
        ToolCallRecord("stronghold__tool_brain_read", {"path": "PRIVATE PATH"}, "PRIVATE NOTE", ok=False),
        ToolCallRecord("legacy_tool", {}, "PRIVATE LEGACY RESULT"),
    ]
    asyncio.run(review.finish("request", [], "draft", None, None, 0, records=records))
    question = dispatch.await_args.args[3]["question"]
    assert "'stronghold__tool_skill_propose': succeeded" in question
    assert "'stronghold__tool_brain_read': failed or declined" in question
    assert "'legacy_tool': outcome unknown" in question
    assert "PRIVATE" not in question
    assert "Arguments and results are hidden" in question
    assert len([line for line in question.splitlines() if line.startswith("- '")]) == review.MAX_OTHER_TOOL_CALLS
    assert "list truncated" in question


def test_delegated_calls_reach_reviewer_grouped_without_private_details(monkeypatch):
    monkeypatch.setattr(review.agent_routing, "roster_for", AsyncMock(return_value=[SimpleNamespace(id="reviewer")]))
    monkeypatch.setattr(review.approvals, "review", AsyncMock(return_value=None))
    dispatch = AsyncMock(return_value="reviewed")
    monkeypatch.setattr(review, "dispatch_with_progress", dispatch)
    calls, token = review.delegation.bind_tools()
    try:
        review.delegation.record_tools("mathematician", {"tool_calls": [
            {"name": "tool_math_continue", "ok": True, "arguments": {"secret": "PRIVATE"}, "result": "PRIVATE"}
        ] * 30 + [{"name": "tool_math_fail", "ok": False}, {"name": "old_tool"}],
            "delegated_tool_calls": [{"agent": "worker", "name": "worker_tool", "ok": True}]})
        asyncio.run(review.finish("request", [], "draft", None, None, 0, delegated_calls=calls))
        question = dispatch.await_args.args[3]["question"]
        assert "'tool_math_continue': succeeded (agent 'mathematician', count 30)" in question
        assert "'tool_math_fail': failed or declined" in question
        assert "'old_tool': outcome unknown" in question
        assert "'worker_tool': succeeded (agent 'worker', count 1)" in question
        assert "PRIVATE" not in question
    finally:
        review.delegation.reset_tools(token)
    fresh, token = review.delegation.bind_tools()
    try:
        assert fresh == []
    finally:
        review.delegation.reset_tools(token)
