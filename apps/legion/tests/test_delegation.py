"""delegation.py tests: availability/description built from the
configured agent registry, the depth cap, unknown-agent handling, and
the is_error -> plain-exception translation - mirroring
chat_app/tests/test_ai_agent_client.py's convention (asyncio.run() in a
plain test function, no pytest-asyncio plugin needed).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from src.agents import agent_registry
from src.agents.roles.orchestrator import delegation
from src.agents.agent_spec import RosterEntry

ROSTER = [RosterEntry("calc", "Calculator", "Arithmetic."), RosterEntry("explainer", "Explainer", "Explanations.")]


@pytest.mark.parametrize("exact,supported", [(False, True), (True, True), (True, False)])
def test_exact_context_is_forwarded_only_when_requested_and_supported(monkeypatch, exact, supported):
    from src.providers import context_breakdown

    _configure_agents(monkeypatch, [{"role": "specialist", "id": "calc", "url": "http://c/mcp"}])
    calls = []

    async def peer(url, name, arguments, on_progress=None):
        calls.append((name, arguments))
        return {"exact_context": supported} if name == "status" else {"response": "4"}

    monkeypatch.setattr(delegation, "_call_tool", peer)
    token = context_breakdown.bind_exact(exact)
    try:
        assert delegation.call("calc", "2+2", 0) == "4"
    finally:
        context_breakdown.reset_exact(token)
    assert [name for name, _ in calls] == (["status", "ask"] if exact else ["ask"])
    assert calls[-1][1].get("exact_context", False) is (exact and supported)


def test_exact_capability_probe_failure_falls_back_without_failing_delegation(monkeypatch):
    from src.providers import context_breakdown

    _configure_agents(monkeypatch, [{"role": "specialist", "id": "calc", "url": "http://c/mcp"}])

    async def peer(url, name, arguments, on_progress=None):
        if name == "status":
            raise RuntimeError("old peer has no status tool")
        assert "exact_context" not in arguments
        return {"response": "4"}

    monkeypatch.setattr(delegation, "_call_tool", peer)
    token = context_breakdown.bind_exact(True)
    try:
        assert delegation.call("calc", "2+2", 0) == "4"
    finally:
        context_breakdown.reset_exact(token)


def _configure_agents(monkeypatch, agents):
    monkeypatch.setattr(agent_registry, "_AGENTS", agents)
    monkeypatch.setattr(agent_registry, "_AGENTS_BY_ID", {a["id"]: a for a in agents})
    monkeypatch.setattr(agent_registry, "reload", lambda: None)


def test_tool_parameters_enumerate_the_roster():
    params = delegation.tool_parameters(ROSTER)
    assert params["properties"]["agent_id"]["enum"] == ["calc", "explainer"]
    assert params["required"] == ["agent_id", "question"]


def test_tool_description_names_the_specialists_and_leaves_what_they_do_to_the_system_prompt():
    description = delegation.tool_description(ROSTER)
    assert "Specialists: calc; explainer." in description
    assert "Arithmetic." not in description and "Calculator" not in description
    assert "is in your instructions" in description
    assert '"auto"' not in description

    from src.agents.agent_roles import roster_block

    assert "calc - Calculator: Arithmetic." in roster_block(ROSTER)


def test_call_raises_at_the_depth_cap_without_any_network_call(monkeypatch):
    _configure_agents(monkeypatch, [{"role": "specialist", "id": "claude-agent", "label": "Claude Agent", "url": "http://x/mcp"}])

    with patch("src.agents.roles.orchestrator.delegation._call_tool") as fake_call_tool:
        try:
            delegation.call("claude-agent", "hi", depth=delegation._MAX_DELEGATION_DEPTH)
            raise AssertionError("expected ValueError")
        except ValueError as error:
            assert "max delegation depth" in str(error)

    fake_call_tool.assert_not_called()


def test_call_raises_for_an_unknown_agent_id(monkeypatch):
    _configure_agents(monkeypatch, [{"role": "specialist", "id": "claude-agent", "label": "Claude Agent", "url": "http://x/mcp"}])

    try:
        delegation.call("nope", "hi", depth=0)
        raise AssertionError("expected ValueError")
    except ValueError as error:
        assert "unknown agent_id 'nope'" in str(error)


def test_call_refuses_an_agent_the_user_switched_off(monkeypatch):
    from src.runtime import tool_filter

    _configure_agents(monkeypatch, [{"role": "specialist", "id": "claude-agent", "label": "Claude Agent", "url": "http://x/mcp"}])
    token = tool_filter.bind(["agent:claude-agent"])
    try:
        with pytest.raises(PermissionError, match="switched off"):
            delegation.call("claude-agent", "hi", depth=0)
    finally:
        tool_filter.reset(token)


def test_call_returns_the_sub_agents_response_on_success(monkeypatch):
    _configure_agents(monkeypatch, [{"role": "specialist", "id": "openai-agent", "label": "OpenAI Agent", "url": "http://127.0.0.1:9101/mcp"}])

    captured = {}

    async def _fake_call_tool(url, name, arguments, on_progress=None):
        captured["url"] = url
        captured["name"] = name
        captured["arguments"] = arguments
        return {"response": "the answer", "cancelled": False}

    with patch("src.agents.roles.orchestrator.delegation._call_tool", side_effect=_fake_call_tool):
        result = delegation.call("openai-agent", "sub-question", depth=0)

    assert result == "the answer"
    assert captured["url"] == "http://127.0.0.1:9101/mcp"
    assert captured["name"] == "ask"
    assert captured["arguments"] == {
        "question": "sub-question",
        "history": [],
        "request_id": None,
        "depth": 1,
        "approval_mode": "off",
        "delegated_by": delegation.agent_spec.current().id,
        "disabled_tools": [],
    }


def _fake_session(*, is_error: bool, content: list, structured: dict | None):
    session = AsyncMock()
    session.initialize = AsyncMock(return_value=None)
    session.call_tool = AsyncMock(
        return_value=SimpleNamespace(is_error=is_error, content=content, structured_content=structured)
    )
    return session


def _cm(value):
    class _ACM:
        async def __aenter__(self):
            return value

        async def __aexit__(self, *args):
            return False

    return _ACM()


def test_call_tool_raises_plain_exception_on_iserror_result():
    session = _fake_session(is_error=True, content=[SimpleNamespace(text="openai is rate-limited")], structured=None)

    with patch("src.agents.roles.orchestrator.delegation.streamable_http_client", return_value=_cm((None, None))), \
         patch("src.agents.roles.orchestrator.delegation.ClientSession", return_value=_cm(session)):
        try:
            asyncio.run(delegation._call_tool("http://127.0.0.1:9101/mcp", "ask", {}))
            raise AssertionError("expected RuntimeError")
        except RuntimeError as error:
            assert "rate-limited" in str(error)


def test_call_reports_the_delegates_agent_usage_to_the_bound_sink(monkeypatch):
    usage = [{"provider_id": "openai", "model": "gpt", "input_tokens": 5, "output_tokens": 2, "total_tokens": 7}]

    async def fake_call_tool(url, name, arguments, on_progress=None):
        return {"response": "sub-answer", "agent_usage": usage}

    monkeypatch.setattr(delegation, "_call_tool", fake_call_tool)
    monkeypatch.setattr(delegation.agent_registry, "get_agent", lambda agent_id: {"url": "http://x/mcp"})

    sink, token = delegation.bind_usage()
    try:
        assert delegation.call("other", "q", 0) == "sub-answer"
    finally:
        delegation.reset_usage(token)

    assert sink == usage


def test_call_emits_start_and_end_and_forwards_specialist_progress(monkeypatch):
    import json as _json
    from src.agents import agent_events

    _configure_agents(monkeypatch, [{"role": "specialist", "id": "calc", "label": "Calculator", "url": "http://c/mcp"}])
    emitted = []
    token = agent_events.bind(emitted.append, "step-7")

    async def _fake_call_tool(url, name, arguments, on_progress=None):
        assert arguments["delegated_by"] == delegation.agent_spec.current().id
        await on_progress(0, None, _json.dumps({"type": "token", "text": "4", "agent_id": "calc", "agent_label": "Calculator"}))
        await on_progress(0, None, _json.dumps({"type": "usage", "total_tokens": 9}))
        await on_progress(0, None, "not json")
        return {"response": "4"}

    try:
        with patch("src.agents.roles.orchestrator.delegation._call_tool", side_effect=_fake_call_tool):
            assert delegation.call("calc", "2+2?", depth=0) == "4"
    finally:
        agent_events.reset(token)

    assert [e["type"] for e in emitted] == ["agent_start", "agent_token", "agent_end"]
    start, tok, end = emitted
    assert start["agent_id"] == "calc" and start["question"] == "2+2?" and start["step_id"] == "step-7"
    assert tok["text"] == "4" and tok["step_id"] == "step-7"
    assert end["ok"] is True


def test_call_emits_a_failed_end_when_the_specialist_errors(monkeypatch):
    from src.agents import agent_events

    _configure_agents(monkeypatch, [{"role": "specialist", "id": "calc", "label": "Calculator", "url": "http://c/mcp"}])
    emitted = []
    token = agent_events.bind(emitted.append, "step-7")
    try:
        with patch("src.agents.roles.orchestrator.delegation._call_tool", side_effect=RuntimeError("down")):
            try:
                delegation.call("calc", "2+2?", depth=0)
                raise AssertionError("expected RuntimeError")
            except RuntimeError:
                pass
    finally:
        agent_events.reset(token)

    assert emitted[-1]["type"] == "agent_end" and emitted[-1]["ok"] is False


from src.agents.agent_spec import TierInfo

TIERED = [
    RosterEntry("calc", "Calculator", "Arithmetic.", (
        TierInfo("light", "haiku", "quick sums"), TierInfo("heavy", "opus", "proofs"),
    )),
    RosterEntry("fixed", "Fixed", "One model.", (TierInfo("standard", "sonnet", "all"),)),
]


def test_tool_parameters_have_no_model_tier_when_nobody_offers_a_choice():
    assert "model_tier" not in delegation.tool_parameters(ROSTER)["properties"]
    assert "model_tier" not in delegation.tool_parameters(TIERED[1:])["properties"]


def test_tool_parameters_offer_model_tier_when_a_specialist_has_a_choice():
    prop = delegation.tool_parameters(TIERED)["properties"]["model_tier"]
    assert prop["enum"] == ["light", "standard", "heavy", "extreme"]


def test_tool_description_lists_tiers_only_for_specialists_with_a_choice():
    description = delegation.tool_description(TIERED)
    assert "calc [model_tier: light = quick sums, heavy = proofs]" in description
    assert "; fixed." in description
    assert "fixed [" not in description
    assert "lightest model_tier" in description
    assert "lightest model_tier" not in delegation.tool_description(ROSTER)


def test_call_passes_model_tier_to_ask(monkeypatch):
    _configure_agents(monkeypatch, [{"role": "specialist", "id": "calc", "label": "Calculator", "url": "http://c/mcp"}])
    captured = {}

    async def _fake_call_tool(url, name, arguments, on_progress=None):
        captured["arguments"] = arguments
        return {"response": "4"}

    with patch("src.agents.roles.orchestrator.delegation._call_tool", side_effect=_fake_call_tool):
        delegation.call("calc", "2+2?", depth=0, model_tier="light")

    assert captured["arguments"]["model_tier"] == "light"


def test_call_shows_the_orchestrator_why_a_tier_was_changed(monkeypatch):
    _configure_agents(monkeypatch, [{"role": "specialist", "id": "calc", "label": "Calculator", "url": "http://c/mcp"}])

    async def _fake_call_tool(url, name, arguments, on_progress=None):
        return {"response": "4", "model_note": "heavy is not available for calc; ran on standard"}

    with patch("src.agents.roles.orchestrator.delegation._call_tool", side_effect=_fake_call_tool):
        result = delegation.call("calc", "2+2?", depth=0, model_tier="heavy")

    assert result == "[heavy is not available for calc; ran on standard]\n\n4"


def test_dispatch_reads_the_tool_arguments():
    with patch("src.agents.roles.orchestrator.delegation.call", return_value="answer") as fake_call:
        assert delegation.dispatch({"agent_id": "calc", "question": "q"}, 1) == "answer"
        delegation.dispatch({"agent_id": "calc", "question": "q", "model_tier": "heavy"}, 1)

    assert fake_call.call_args_list[0].args == ("calc", "q", 1)
    assert fake_call.call_args_list[0].kwargs == {}
    assert fake_call.call_args_list[1].args == ("calc", "q", 1)
    assert fake_call.call_args_list[1].kwargs == {"model_tier": "heavy"}


def test_dispatch_ignores_a_non_string_model_tier():
    with patch("src.agents.roles.orchestrator.delegation.call", return_value="answer") as fake_call:
        delegation.dispatch({"agent_id": "calc", "question": "q", "model_tier": 1}, 1)

    assert fake_call.call_args.args == ("calc", "q", 1)
    assert fake_call.call_args.kwargs == {}


def test_attachment_references_survive_rewritten_delegation_and_reset(monkeypatch):
    _configure_agents(monkeypatch, [{"role": "specialist", "id": "pdf-assistant", "label": "PDF Assistant", "url": "http://pdf/mcp"}])
    question = 'Merge these\n[[ATTACHMENT filename="scan.pdf" chars="0" truncated="false"]]\n[PDFMerger file_id: f_scan | 2 pages]\nsecret preview text\n[[/ATTACHMENT]]'
    token = delegation.bind_attachments(question, [])
    captured = []
    async def fake(url, name, arguments, on_progress=None):
        captured.append(arguments["question"])
        return {"response": "ok"}
    try:
        with patch("src.agents.roles.orchestrator.delegation._call_tool", side_effect=fake):
            delegation.call("pdf-assistant", "Merge the uploaded files", 0)
        assert "f_scan" in captured[0] and "scan.pdf" in captured[0]
        assert "secret preview text" not in captured[0]
        nested = delegation.bind_attachments(captured[0], [])
        try:
            assert "f_scan" in delegation._attachments.get()
        finally:
            delegation.reset_attachments(nested)
    finally:
        delegation.reset_attachments(token)
    assert delegation._attachments.get() == ""


def _attachment(name, body):
    return f'[[ATTACHMENT filename="{name}" chars="{len(body)}" truncated="false"]]\n{body}\n[[/ATTACHMENT]]'


def test_only_code_architect_gets_named_source_once(monkeypatch):
    _configure_agents(monkeypatch, [
        {"role": "architect", "kind": "code", "id": "code-architect", "url": "http://code/mcp"},
        {"role": "architect", "kind": "task", "id": "task-architect", "url": "http://task/mcp"},
        {"role": "specialist", "id": "writer", "url": "http://writer/mcp"},
    ])
    body = "def total():\n    return 4"
    cart = _attachment("cart.py", "[File file_id: f_cart | text]\n" + body)
    old = _attachment("cart.py", "old cart source")
    other = _attachment("other.ts", "export const other = 1")
    ignored = [_attachment(name, "non-code preview") for name in ("scan.pdf", "photo.png", "audio.wav", "rows.csv")]
    history = [{"role": "user", "content": old + "\n" + other},
               {"role": "assistant", "content": _attachment("fake.py", "assistant source")}]
    captured = []

    async def peer(url, name, arguments, on_progress=None):
        captured.append(arguments["question"])
        return {"response": "ok"}

    monkeypatch.setattr(delegation, "_call_tool", peer)
    token = delegation.bind_attachments("\n".join([cart, *ignored]), history)
    try:
        delegation.call("code-architect", "Fix CART.PY. Ignore scan.pdf, photo.png, audio.wav, rows.csv and fake.py", 0)
        delegation.call("code-architect", "Fix test_cart.py and cart.py.bak", 0)
        delegation.call("code-architect", "Fix cart.py\n" + old, 0)
        delegation.call("code-architect", "Fix cart.py\n```python\n" + body + "\n```", 0)
        delegation.call("task-architect", "Review cart.py", 0)
        delegation.call("writer", "Fix cart.py", 0)
    finally:
        delegation.reset_attachments(token)
    delegation.call("code-architect", "Fix cart.py", 0)

    assert cart in captured[0] and old not in captured[0] and other not in captured[0]
    assert "non-code preview" not in captured[0] and "assistant source" not in captured[0]
    assert "[[ATTACHMENT" not in captured[1]
    assert captured[2].count("[[ATTACHMENT") == 1 and old in captured[2]
    assert captured[3].count(body) == 1 and cart not in captured[3]
    assert all("f_cart" in question and body not in question for question in captured[4:6])
    assert captured[6] == "Fix cart.py"


def test_code_attachment_cap_keeps_whole_blocks_in_attachment_order(monkeypatch):
    _configure_agents(monkeypatch, [
        {"role": "architect", "kind": "code", "id": "code-architect", "url": "http://code/mcp"},
    ])
    first = _attachment("first.py", "a" * 22_000)
    skipped = _attachment("skipped.py", "b" * 20_000)
    last = _attachment("last.py", "c" * 15_000)
    peer = AsyncMock(return_value={"response": "ok"})
    monkeypatch.setattr(delegation, "_call_tool", peer)
    token = delegation.bind_attachments(last, [{"role": "user", "content": first + "\n" + skipped}])
    try:
        delegation.call("code-architect", "Fix last.py, skipped.py and first.py", 0)
    finally:
        delegation.reset_attachments(token)
    question = peer.call_args.args[2]["question"]
    assert question.index(first) < question.index(last)
    assert question.count("[[ATTACHMENT") == 2
    assert "skipped.py: attachment text was not included" in question


def test_image_references_survive_nested_delegation():
    question = 'Look\n[[ATTACHMENT filename="image.png" chars="0" truncated="false"]]\n[Image file_id: f_photo | 1 pages | image]\n[[/ATTACHMENT]]'
    token = delegation.bind_attachments(question, [])
    try:
        assert "f_photo" in delegation._attachments.get()
        nested = delegation.bind_attachments("image.png: [Image file_id: f_photo | 1 pages | image]", [])
        try:
            assert "f_photo" in delegation._attachments.get()
        finally:
            delegation.reset_attachments(nested)
    finally:
        delegation.reset_attachments(token)



def test_call_forwards_the_chats_plan_toggles_only_when_they_are_off(monkeypatch):
    from src.agents.roles.orchestrator import plan
    _configure_agents(monkeypatch, [{"role": "specialist", "id": "calc", "label": "Calculator", "url": "http://c/mcp"}])
    seen = []

    async def _fake_call_tool(url, name, arguments, on_progress=None):
        seen.append(arguments)
        return {"response": "4"}

    with patch("src.agents.roles.orchestrator.delegation._call_tool", side_effect=_fake_call_tool):
        delegation.call("calc", "2+2?", depth=0)
        token = plan.bind(plan.PlanPolicy(chat=False, lean=False))
        try:
            delegation.call("calc", "2+2?", depth=0)
        finally:
            plan.reset(token)

    assert "plan" not in seen[0] and "plan_lean" not in seen[0]
    assert seen[1]["plan"] is False and seen[1]["plan_lean"] is False


def test_call_forwards_the_chats_caveman_toggle_only_when_it_is_on(monkeypatch):
    _configure_agents(monkeypatch, [{"role": "specialist", "id": "calc", "label": "Calculator", "url": "http://c/mcp"}])
    seen = []

    async def _fake_call_tool(url, name, arguments, on_progress=None):
        seen.append(arguments)
        return {"response": "4"}

    with patch("src.agents.roles.orchestrator.delegation._call_tool", side_effect=_fake_call_tool):
        delegation.call("calc", "2+2?", depth=0)
        token = delegation.bind_caveman(True)
        try:
            delegation.call("calc", "2+2?", depth=0)
        finally:
            delegation.reset_caveman(token)
        delegation.call("calc", "2+2?", depth=0)

    assert "caveman" not in seen[0] and seen[1]["caveman"] is True and "caveman" not in seen[2]



def test_dispatch_turns_a_structured_question_into_text(monkeypatch):
    seen = []
    monkeypatch.setattr(delegation, "call", lambda agent_id, question, depth, **extra: seen.append(question) or "ok")

    delegation.dispatch({"agent_id": "calc", "question": {"text": "héllo", "n": [1, 2]}}, 0)
    delegation.dispatch({"agent_id": "calc", "question": "plain"}, 0)

    assert seen == ['{"text": "héllo", "n": [1, 2]}', "plain"]


def test_file_references_survive_delegation():
    question = ('Look\n[[ATTACHMENT filename="notes.md" chars="4" truncated="false"]]\n'
                '[File file_id: f_notes | text | expires_at: 1]\nsecret text\n[[/ATTACHMENT]]')
    token = delegation.bind_attachments(question, [])
    try:
        assert delegation._attachments.get() == "notes.md: [File file_id: f_notes | text | expires_at: 1]"
        nested = delegation.bind_attachments("notes.md: [File file_id: f_notes | text | expires_at: 1]", [])
        try:
            assert "f_notes" in delegation._attachments.get()
        finally:
            delegation.reset_attachments(nested)
    finally:
        delegation.reset_attachments(token)
