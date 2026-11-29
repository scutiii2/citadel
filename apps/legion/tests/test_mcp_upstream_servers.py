"""Tools of Legion's own MCP connections (bard__..., lens__...) reach an agent only through its tools.allow."""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from mcp import types

from src.agents import agent_routing, agent_spec
from src.agents.agent_spec import ToolScope
from src.runtime import approvals
from src.tools.mcp_client import mcp_upstream


def tool(name: str) -> types.Tool:
    return types.Tool(name=name, description="d", input_schema={"type": "object"})


# main is Armory; bard and lens are Legion connections; main__bard__* is Armory's proxied extension of the same name.
CATALOG = [tool("main__tool_ticket_create"), tool("main__bard__tool_bard_speak"), tool("main__scribe__tool_x"),
           tool("bard__tool_bard_speak"), tool("lens__tool_ocr")]


def agent(allow=(), deny=()):
    return SimpleNamespace(id="a", tools=ToolScope(tuple(allow), tuple(deny)))


@pytest.fixture
def upstream(monkeypatch):
    calls: list[str] = []

    def call(name, arguments, **extra):
        calls.append(name)
        return types.CallToolResult(content=[types.TextContent(type="text", text="ok")])

    monkeypatch.setattr(mcp_upstream.client, "list_tools", lambda: CATALOG)
    monkeypatch.setattr(mcp_upstream.client, "call_tool", call)
    return calls


def listed(allow=(), deny=(), enabled=()):
    with patch.object(mcp_upstream.agent_spec, "current", return_value=agent(allow, deny)):
        return [t.name for t in mcp_upstream.list_tools()]


def test_allows_explicitly_needs_a_matching_allow_glob():
    assert ToolScope().allows_explicitly("bard__x") is False
    assert ToolScope(("bard__*",)).allows_explicitly("bard__x") is True
    assert ToolScope(("bard__*",)).allows_explicitly("lens__x") is False
    assert ToolScope(("bard__*",), ("*x",)).allows_explicitly("bard__x") is False


def test_an_agent_without_an_allow_list_sees_every_main_tool_and_no_connection(upstream):
    # Armory's own tools, proxied extensions included, are open to every agent; a connection never is.
    assert listed() == ["main__tool_ticket_create", "main__bard__tool_bard_speak", "main__scribe__tool_x"]


def test_an_allow_glob_offers_a_connections_tools(upstream):
    names = listed(allow=("bard__*", "lens__*"))
    assert "bard__tool_bard_speak" in names and "lens__tool_ocr" in names
    assert "main__tool_ticket_create" not in names  # an allow list also narrows the main tools


def test_deny_wins_over_allow(upstream):
    assert listed(allow=("bard__*",), deny=("*speak",)) == []


def test_a_connection_is_offered_beside_a_proxied_extension_of_the_same_name(upstream):
    # Nothing merges the two any more: main__bard__* and bard__* both match bard__*.
    assert listed(allow=("bard__*",)) == ["main__bard__tool_bard_speak", "bard__tool_bard_speak"]


def test_a_tool_the_user_switched_off_is_not_offered(upstream, monkeypatch):
    monkeypatch.setattr(mcp_upstream.tool_filter, "is_blocked", lambda name: name == "lens__tool_ocr")
    names = listed(allow=("bard__*", "lens__*"))
    assert "lens__tool_ocr" not in names and "bard__tool_bard_speak" in names


def test_shared_extensions_offers_the_connection_and_the_armory_extension(upstream, monkeypatch):
    shared = agent_spec.load_file(Path(__file__).resolve().parents[1] / "agents" / "shared-extensions.json")
    monkeypatch.setattr(agent_spec, "current", lambda: shared)
    assert "bard__tool_bard_speak" in [tool.name for tool in mcp_upstream.list_tools()]
    monkeypatch.setattr(mcp_upstream.client, "list_tools", lambda: CATALOG[:3])  # no connection: Armory's copy is still there
    assert "main__bard__tool_bard_speak" in [tool.name for tool in mcp_upstream.list_tools()]


@pytest.mark.parametrize("agent_id, names", [
    ("pdf-assistant", ["tool_pdf_inspect", "tool_pdf_listFiles", "tool_pdf_merge"]),
    ("shared-extensions", ["tool_media_probe", "tool_media_download", "tool_media_status",
                           "tool_media_listFiles", "tool_media_package", "tool_media_packages"]),
])
def test_an_agent_is_offered_the_armory_tools_it_is_for(upstream, monkeypatch, agent_id, names):
    spec = agent_spec.load_file(Path(__file__).resolve().parents[1] / "agents" / f"{agent_id}.json")
    monkeypatch.setattr(agent_spec, "current", lambda: spec)
    offered = [f"main__{name}" for name in names]
    monkeypatch.setattr(mcp_upstream.client, "list_tools", lambda: [tool(name) for name in offered])
    assert [listed_tool.name for listed_tool in mcp_upstream.list_tools()] == offered


@pytest.mark.parametrize("name, sent, read", [
    ("tool_ticket_create", '{\n  "rows": [\n    "a  b",\n    "é"\n  ]\n}', '{"rows":["a  b","é"]}'),
    ("tool_ticket_create", "{not json", "{not json"),
    ("tool_ticket_create", "two\n  lines", "two\n  lines"),
    ("bard__tool_bard_speak", '{\n  "ok": true\n}', '{\n  "ok": true\n}'),  # an outside server's text is its own
])
def test_citadel_json_reaches_the_model_without_indentation(upstream, monkeypatch, name, sent, read):
    monkeypatch.setattr(mcp_upstream.client, "call_tool", lambda *args, **kwargs: types.CallToolResult(
        content=[types.TextContent(type="text", text=sent)]))
    monkeypatch.setattr(mcp_upstream, "_injection_detected", lambda provider, sample: False)
    assert call(name, allow=("tool_*", "bard__*")) == read


@pytest.mark.parametrize("name", ["tool_ticket_create", "tool_web_search", "bard__tool_bard_speak"])
def test_an_error_result_is_marked_as_failed(upstream, monkeypatch, name):
    monkeypatch.setattr(mcp_upstream.client, "call_tool", lambda *args, **kwargs: types.CallToolResult(
        content=[types.TextContent(type="text", text="Table not found")], is_error=True))
    monkeypatch.setattr(mcp_upstream, "_injection_detected", lambda provider, sample: False)
    text = call(name, allow=("tool_*", "bard__*"))
    assert isinstance(text, mcp_upstream.FailedToolText) and text == "Table not found"
    # Only a Citadel numbered failure may drive the turn guard.
    assert not isinstance(text, mcp_upstream.NumberedFailureText)


@pytest.mark.parametrize("name, sent, failed", [
    ("stronghold__tool_ticket_createTicket", '{"ok": false, "id": 0, "message": "refused"}', True),
    ("stronghold__tool_ticket_createTicket", '{"ok": true, "id": 7}', False),
    ("stronghold__tool_ticket_createTicket", "{not json", False),
    ("tool_ticket_create", '{"ok": false}', False),  # elsewhere "ok" is the tool's own data
])
def test_a_stronghold_refusal_is_marked_as_failed(upstream, monkeypatch, name, sent, failed):
    monkeypatch.setattr(mcp_upstream.client, "call_tool", lambda *args, **kwargs: types.CallToolResult(
        content=[types.TextContent(type="text", text=sent)]))
    monkeypatch.setattr(mcp_upstream.internal_auth, "requester_meta", lambda: None)
    monkeypatch.setattr(mcp_upstream, "_injection_detected", lambda provider, sample: False)
    text = call(name, allow=("tool_*", "stronghold__*"))
    assert isinstance(text, mcp_upstream.FailedToolText) is failed


def test_no_tool_is_blocked_outside_a_turn():
    assert mcp_upstream.tool_filter.is_blocked("bard__tool_bard_speak") is False


def call(name, allow=(), deny=()):
    with patch.object(mcp_upstream.agent_spec, "current", return_value=agent(allow, deny)):
        return mcp_upstream.call_tool(name, {})


def test_a_call_by_exact_name_reaches_the_connection_not_the_proxied_extension(upstream):
    assert call("bard__tool_bard_speak", allow=("bard__*",)) == "ok"
    assert upstream == ["bard__tool_bard_speak"]


def test_a_bare_main_tool_name_still_reaches_the_built_in(upstream):
    assert call("tool_ticket_create") == "ok"
    assert upstream == ["main__tool_ticket_create"]


def test_a_connection_tool_the_allow_list_does_not_name_is_refused(upstream):
    with pytest.raises(PermissionError):
        call("lens__tool_ocr", allow=("bard__*",))
    with pytest.raises(PermissionError):
        call("lens__tool_ocr")  # an empty allow list never exposes a connection
    assert upstream == []


def test_a_denied_or_switched_off_connection_tool_is_refused(upstream, monkeypatch):
    with pytest.raises(PermissionError):
        call("bard__tool_bard_speak", allow=("bard__*",), deny=("*speak",))
    monkeypatch.setattr(mcp_upstream.tool_filter, "is_blocked", lambda name: name == "bard__tool_bard_speak")
    with pytest.raises(PermissionError):
        call("bard__tool_bard_speak", allow=("bard__*",))
    assert upstream == []


def test_requester_metadata_reaches_armory_and_stronghold_with_chat_id_only_for_stronghold(upstream, monkeypatch):
    meta = {"requester_token": "test-requester", "chat_id": "chat-1"}
    monkeypatch.setattr(mcp_upstream.internal_auth, "requester_meta", lambda: meta.copy())
    stack_tool = "stronghold__tool_stack_add"
    monkeypatch.setattr(mcp_upstream.client, "list_tools", lambda: [*CATALOG, tool(stack_tool)])
    assert stack_tool not in listed()
    assert listed(allow=("stronghold__*",)) == [stack_tool]
    with patch.object(mcp_upstream.client, "call_tool", wraps=mcp_upstream.client.call_tool) as dispatch:
        assert call("lens__tool_ocr", allow=("lens__*",)) == "ok"
        dispatch.assert_called_once_with("lens__tool_ocr", {})
        dispatch.reset_mock()
        assert call("tool_ticket_create") == "ok"
        dispatch.assert_called_once_with("main__tool_ticket_create", {}, meta={"requester_token": "test-requester"})
        dispatch.reset_mock()
        assert call(stack_tool, allow=("stronghold__*",)) == "ok"
        dispatch.assert_called_once_with(stack_tool, {}, meta=meta)


def test_an_outside_read_only_hint_does_not_skip_approval(upstream, monkeypatch):
    annotated = CATALOG[-1].model_copy(update={"annotations": types.ToolAnnotations(read_only_hint=True)})
    monkeypatch.setattr(mcp_upstream.client, "list_tools", lambda: [annotated])
    assert listed(allow=("lens__*",)) == ["lens__tool_ocr"]
    policy = approvals.ApprovalPolicy("ask", read_only_check=mcp_upstream.is_read_only_builtin)
    assert policy.needs_approval("lens__tool_ocr") is True


def test_the_roster_check_sees_every_connections_tools(upstream):
    names = agent_routing._live_tool_names()
    assert "tool_ticket_create" in names and "bard__tool_bard_speak" in names and "lens__tool_ocr" in names


def test_a_glob_that_matches_no_tool_of_any_connection_is_warned_about(upstream, caplog):
    with patch.object(mcp_upstream.agent_spec, "current", return_value=agent(allow=("lens__*", "nope__*"), deny=("nope__*",))):
        with caplog.at_level(logging.WARNING):
            mcp_upstream.warn_unmatched_tool_globs()
    assert caplog.text.count("nope__*") == 1
    assert "lens__*" not in caplog.text
