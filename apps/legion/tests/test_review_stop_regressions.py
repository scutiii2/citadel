import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src import server
from src.agents import agent_registry, agent_roles, agent_spec
from src.agents.roles.architect.executor import DagExecutor, call_worker
from src.agents.roles.architect.types import Unit
from src.agents.roles.orchestrator import catalog, delegation, review_enforcement
from src.providers.base_provider import ChatResult
from src.runtime import tool_filter


def test_catalog_and_prompt_respect_review_reservation(monkeypatch):
    agents = [{"id": "review-architect", "role": "architect", "kind": "review"},
              {"id": "research-architect", "role": "architect", "kind": "research"}]
    monkeypatch.setattr(agent_spec, "_current", replace(agent_spec.current(), role="orchestrator"))
    assert "review-architect" in catalog.build(agents).architect_ids
    token = tool_filter.bind(tool_filter.blocked() | {tool_filter.REVIEW_RESERVED})
    try:
        assert catalog.build(agents).architect_ids == {"research-architect"}
        prompt = agent_roles.system_prompt_for()
        assert "Do not add any step that verifies or checks results through any architect" in prompt
        assert "is not unavailable" in prompt
    finally:
        tool_filter.reset(token)


def test_no_answer_fails_worker_once_and_keeps_usage_and_tools(monkeypatch):
    agent = {"id": "worker", "role": "specialist", "url": "http://worker/mcp"}
    monkeypatch.setattr(agent_registry, "reload", lambda: None)
    monkeypatch.setattr(agent_registry, "get_agent", lambda _: agent)
    calls = []
    async def peer(*args, **kwargs):
        calls.append(1)
        return {"response": "Tool limit reached", "no_answer": True,
                "agent_usage": [{"agent_id": "worker"}], "tool_calls": [{"name": "search", "ok": True}]}
    monkeypatch.setattr(delegation, "_ask_linked", peer)
    usage, usage_token = delegation.bind_usage()
    tools, tools_token = delegation.bind_tools()
    try:
        async def run():
            return await DagExecutor(emit_agent_events=False).run(
                [Unit("one", "search", agent_id="worker")], call_worker)
        result = asyncio.run(run())["one"]
        assert result.status == "failed" and result.error == "Tool limit reached"
        assert len(calls) == 1
        assert usage == [{"agent_id": "worker"}]
        assert tools == [{"agent": "worker", "name": "search", "ok": True}]
    finally:
        delegation.reset_tools(tools_token)
        delegation.reset_usage(usage_token)


def test_top_level_stop_notice_is_unchanged(monkeypatch):
    monkeypatch.setattr(server.agent_config, "run_chat", AsyncMock(return_value=ChatResult(response="Budget reached", no_answer=True)))
    monkeypatch.setattr(server.usage_log, "append", AsyncMock())
    reply = asyncio.run(server.ask("hello"))
    assert reply["response"] == "Budget reached"
    assert reply["no_answer"] is True
    assert reply.get("status") is None


def test_review_question_requires_evidence_and_labels_unchecked(monkeypatch):
    monkeypatch.setattr(review_enforcement.agent_routing, "roster_for", AsyncMock(return_value=[SimpleNamespace(id="reviewer")]))
    monkeypatch.setattr(review_enforcement.approvals, "review", AsyncMock(return_value=None))
    questions = []
    monkeypatch.setattr(delegation, "dispatch", lambda args, depth: questions.append(args["question"]) or "done")
    asyncio.run(review_enforcement.finish("check", [], "draft", None, None, 0))
    question = questions[0]
    assert "tool result from this review or the specialist results" in question
    assert "name the evidence" in question
    assert "not checked, never incorrect" in question
    assert "Check the main claims with your own tools before judging" in question
    assert "group independent calls in one run_tools call, within its step limit" in question
    assert "Write 'verified' only for a claim that a tool result from this review confirms" in question
    assert "A claim supported only by the specialist results is 'not checked'" in question
