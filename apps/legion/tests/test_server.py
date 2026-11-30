"""server.py tests: the ask/status/cancel tool contracts, with
agent_config mocked - MCPServer's @mcp.tool() decorator returns the
wrapped function unchanged, so these are called directly as plain
Python functions, no MCP transport involved. ask is now async,
so tests wrap the call in asyncio.run().
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import ANY, AsyncMock, MagicMock, patch

import pytest

from src import server
from src.providers.base_provider import ChatCancelled, ChatResult, ToolCallRecord


def test_interpret_durably_logs_usage_without_prompt_before_returning(monkeypatch, tmp_path):
    result = ChatResult(response="brief", provider_id="anthropic", model="light-model", total_tokens=17)
    monkeypatch.setattr(server.agent_config, "run_interpret", lambda *args: result)
    monkeypatch.setattr(server.agent_config, "status", lambda: {"context_window": 100, "model": "light-model"})
    monkeypatch.setenv("AI_AGENT_USAGE_DIR", str(tmp_path))
    reply = server.interpret("private conversation", request_id="routing-123", delegated_by="ember")
    paths = list(tmp_path.glob("*.jsonl"))
    assert len(paths) == 1
    row = json.loads(paths[0].read_text(encoding="utf-8"))
    assert row["total_tokens"] == 17
    assert row["request_id"] == "routing-123" and row["delegated_by"] == "ember"
    assert row["agent_id"] == reply["agent_usage"][0]["agent_id"]
    assert "private conversation" not in paths[0].read_text(encoding="utf-8")


def test_ask_and_interpret_usage_record_actual_gateway(monkeypatch):
    result = ChatResult(response="done", gateway="backup", gateway_switches=[
        {"from": "claude", "to": "backup", "reason": "quota"}])
    monkeypatch.setattr(server.agent_config, "run_chat", AsyncMock(return_value=result))
    monkeypatch.setattr(server.agent_config, "run_interpret", lambda *args: result)
    monkeypatch.setattr(server.agent_config, "status", lambda: {"context_window": 100, "model": "default"})
    for reply in (asyncio.run(server.ask("hello")), server.interpret("hello")):
        own = reply["agent_usage"][0]
        assert own["gateway"] == "backup"
        assert own["gateway_switches"] == result.gateway_switches


def test_ask_says_why_the_model_gateway_refused_a_turn(monkeypatch):
    refusal = server.gateway_client.GatewayCallError(422, "gateway_refused", "The provider refused the request.")
    monkeypatch.setattr(server.agent_config, "run_chat", AsyncMock(side_effect=refusal))
    with pytest.raises(server.ToolError, match="The provider refused the request"):
        asyncio.run(server.ask("hello"))


def test_a_failed_ask_logs_its_cause_without_the_message(monkeypatch, caplog):
    async def explode(*args, **kwargs):
        try:
            raise KeyError("private note")
        except KeyError as error:
            raise ExceptionGroup("private group", [RuntimeError("private words")]) from error

    monkeypatch.setattr(server.agent_config, "run_chat", explode)
    with pytest.raises(ExceptionGroup):
        asyncio.run(server.ask("hello", request_id="req-9"))
    assert "ask req-9 (depth 0) failed: ExceptionGroup from RuntimeError" in caplog.text
    assert "private" not in caplog.text


def test_a_refused_turn_logs_the_gateway_status_and_code(monkeypatch, caplog):
    refusal = server.gateway_client.GatewayCallError(422, "gateway_refused", "private words")
    monkeypatch.setattr(server.agent_config, "run_chat", AsyncMock(side_effect=refusal))
    with pytest.raises(server.ToolError):
        asyncio.run(server.ask("hello"))
    assert "GatewayCallError status=422 code=gateway_refused" in caplog.text
    assert "private words" not in caplog.text


def test_ask_returns_the_result_shape_chat_app_expects():
    """ask is now async and forwards the ChatResult from run_chat."""
    async def _run():
        fake_result = ChatResult(
            response="hi there",
            tools_used=["get_status_tool"],
            tool_calls=[ToolCallRecord(name="get_status_tool", arguments={}, result="ok")],
            provider_id="anthropic",
            model="claude-sonnet-5",
            total_tokens=42,
            context_tokens=30,
            context_breakdown=[{"id": "messages", "label": "Messages", "tokens": 30}],
            input_tokens=30,
            output_tokens=12,
        )
        fake_status = {"model": "claude-sonnet-5", "context_window": 200_000}
        with patch("src.server.agent_config.run_chat", new_callable=AsyncMock, return_value=fake_result) as fake_run_chat, \
             patch("src.server.agent_config.status", return_value=fake_status):
            result = await server.ask(
                "hello", history=[{"role": "user", "content": "prior"}],
                request_id="req-1", depth=1,
            )

        fake_run_chat.assert_awaited_once()
        call_args, call_kwargs = fake_run_chat.call_args
        assert call_args == ("hello", [{"role": "user", "content": "prior"}], "req-1", 1)
        assert call_kwargs["on_event"] is None
        assert result == {
            "response": "hi there",
            "tools_used": ["get_status_tool"],
            "tool_calls": [{"name": "get_status_tool", "arguments": {}, "result": "ok", "ok": None}],
            "delegated_tool_calls": [],
            "total_tokens": 42,
            "agent_usage": ANY,
            "input_tokens": 30,
            "output_tokens": 12,
            "context_tokens": 30,
            "context_breakdown": [{"id": "messages", "label": "Messages", "tokens": 30}],
            "context_breakdown_exact": False,
            "context_window": 200_000,
            "provider_id": "anthropic",
            "model": "claude-sonnet-5",
            "cancelled": False,
        }
        own = result["agent_usage"][0]
        assert own["agent_id"] == server._AGENT_ID
        assert own["agent_label"] == server._AGENT_LABEL
        assert (own["provider_id"], own["model"], own["input_tokens"], own["output_tokens"], own["total_tokens"]) == (
            "anthropic", "claude-sonnet-5", 30, 12, 42,
        )
        assert own["delegated_by"] is None
        assert own["started_at"] <= own["finished_at"]

    asyncio.run(_run())


def test_ask_records_delegated_by_and_appends_to_the_usage_log():
    async def _run():
        with patch("src.server.agent_config.run_chat", new_callable=AsyncMock, return_value=ChatResult(response="hi")),              patch("src.server.agent_config.status", return_value={"model": "m", "context_window": 1}),              patch("src.server.usage_log.append", new_callable=AsyncMock) as append:
            result = await server.ask("q", request_id="r-1", depth=1, delegated_by="orchestrator")

        assert result["agent_usage"][0]["delegated_by"] == "orchestrator"
        row = append.await_args.args[0]
        assert row["request_id"] == "r-1" and row["depth"] == 1 and row["delegated_by"] == "orchestrator"

    asyncio.run(_run())


def test_ask_reports_the_prompt_in_the_reply_row_but_not_the_usage_log():
    """The prompt (history + question, never the system prompt) rides back in agent_usage
    for portcullis's chat-turn log; the local JSONL copy stays small."""
    async def _run():
        with patch("src.server.agent_config.run_chat", new_callable=AsyncMock, return_value=ChatResult(response="hi")), \
             patch("src.server.agent_config.status", return_value={"model": "m", "context_window": 1}), \
             patch("src.server.usage_log.append", new_callable=AsyncMock) as append:
            result = await server.ask("now?", history=[{"role": "user", "content": "before"}])

        assert result["agent_usage"][0]["prompt"] == [
            {"role": "user", "content": "before"}, {"role": "user", "content": "now?"},
        ]
        assert "prompt" not in append.await_args.args[0]

    asyncio.run(_run())


def test_ask_defaults_none_arguments_to_empty():
    """ask should default None history/extensions to empty lists."""
    async def _run():
        with patch("src.server.agent_config.run_chat", new_callable=AsyncMock, return_value=ChatResult(response="hi")) as fake_run_chat, \
             patch("src.server.agent_config.status", return_value={"model": "claude-sonnet-5", "context_window": 200_000}):
            await server.ask("hello")

        fake_run_chat.assert_awaited_once()
        call_args, call_kwargs = fake_run_chat.call_args
        assert call_args == ("hello", [], None, 0)
        assert call_kwargs["on_event"] is None

    asyncio.run(_run())


def test_ask_turns_chat_cancelled_into_a_clean_cancelled_result():
    """ask should catch ChatCancelled and return a clean cancelled result."""
    async def _run():
        async def _raise_cancelled(*args, **kwargs):
            raise ChatCancelled()

        with patch("src.server.agent_config.run_chat", new_callable=AsyncMock, side_effect=_raise_cancelled), \
             patch("src.server.agent_config.status", return_value={"model": "claude-sonnet-5", "context_window": 200_000}):
            result = await server.ask("hello", request_id="req-1")

        assert result["cancelled"] is True
        assert result["response"] == "⏹️ Cancelled."
        assert result["tools_used"] == []
        assert result["tool_calls"] == []
        assert result["provider_id"] == server.agent_config.PROVIDER_ID

    asyncio.run(_run())


def test_ask_relays_events_via_ctx_report_progress():
    """ask should build an on_event closure that forwards each event dict
    to ctx.report_progress as a JSON string (progress/total left as
    0/None - chat_app cares only about the message payload, not a
    percentage), and pass it through to run_chat as on_event=..."""
    async def _run():
        async def fake_run_chat(question, history, request_id, depth, on_event=None, caveman=False, approval_mode="off", allowed_tools=None, disabled_tools=None, ask_user=False, plan=True, plan_lean=True, allow_read_only=False, exact_context=False):
            await on_event({"type": "step_start", "id": "1", "tool": "x"})
            return ChatResult(response="done")

        ctx = MagicMock()
        ctx.request_context.meta = {"progress_token": 1}
        ctx.report_progress = AsyncMock()

        with patch("src.server.agent_config.run_chat", new=fake_run_chat), \
             patch("src.server.agent_config.status", return_value={"model": "claude-sonnet-5", "context_window": 200_000}):
            result = await server.ask("q", ctx=ctx)

        assert result["response"] == "done"
        ctx.report_progress.assert_awaited_once()
        _, _, message = ctx.report_progress.call_args.args
        assert json.loads(message) == {
            "type": "step_start", "id": "1", "tool": "x",
            "agent_id": server._AGENT_ID, "agent_label": server._AGENT_LABEL,
        }

    asyncio.run(_run())


def test_ask_passes_no_event_sink_without_ctx(monkeypatch):
    """Without an MCP context, ask passes on_event=None to run_chat."""
    run_chat = AsyncMock(return_value=ChatResult(response="done"))
    monkeypatch.setattr(server.agent_config, "run_chat", run_chat)
    monkeypatch.setattr(server.agent_config, "status", lambda: {"context_window": 200_000})

    assert asyncio.run(server.ask("q"))["response"] == "done"
    run_chat.assert_awaited_once()
    assert run_chat.await_args.kwargs["on_event"] is None


@pytest.mark.parametrize("meta", [None, {}], ids=["no-meta", "no-token"])
def test_ask_passes_no_event_sink_without_progress_token(monkeypatch, meta):
    run_chat = AsyncMock(return_value=ChatResult(response="done"))
    monkeypatch.setattr(server.agent_config, "run_chat", run_chat)
    monkeypatch.setattr(server.agent_config, "status", lambda: {"context_window": 200_000})
    ctx = MagicMock()
    ctx.request_context.meta = meta

    asyncio.run(server.ask("q", ctx=ctx))

    run_chat.assert_awaited_once()
    assert run_chat.await_args.kwargs["on_event"] is None


def test_status_delegates_to_agent_config():
    fake_status = {"provider_id": "anthropic", "model": "claude-sonnet-5", "available": True, "reason": None, "cooldown_seconds_remaining": 0}
    with patch("src.server.agent_config.status", return_value=fake_status),          patch.object(server.agent_config, "PROVIDER_ID", "anthropic"):
        assert server.status() == {
            **fake_status,
            "tool_approval": True,
            "tool_filter": True,
            "tool_filter_all": True,
            "user_questions": True,
                "user_elicitations": True,
            "plan_toggle": True,
            "read_only_approval": True,
            "exact_context": True,
            "user_limits": True,
            "private_extensions": True,
        }


def test_cancel_delegates_to_agent_config():
    with patch("src.server.agent_config.cancel", return_value=True) as fake_cancel:
        result = server.cancel("req-1")

    fake_cancel.assert_called_once_with("req-1")
    assert result == {"cancelled": True}


def test_server_takes_its_identity_from_the_agent_file():
    # conftest points AI_AGENT_FILE at a temp claude-agent.json.
    assert server.SPEC.source is not None
    assert server._AGENT_ID == "claude-agent"
    assert server._AGENT_LABEL == "claude-agent"


def test_main_registers_with_the_spec_flags(monkeypatch):
    calls = {}
    monkeypatch.setattr(server.mcp_upstream, "connect", lambda: None)
    monkeypatch.setattr(server.mcp_upstream, "warn_unmatched_tool_globs", lambda: None)
    monkeypatch.setattr(server.mcp_upstream, "close", lambda: None)
    monkeypatch.setattr(server, "_OWN_TIERS", [{"tier": "light", "id": "haiku", "use_for": "quick"}])
    monkeypatch.setattr(server, "_OWN_EFFORTS", ["off", "low"])
    monkeypatch.setattr(server.agent_registry, "register", lambda *a, **k: calls.setdefault("register", (a, k)))
    monkeypatch.setattr(server.agent_registry, "deregister", lambda agent_id: calls.setdefault("deregister", agent_id))
    monkeypatch.setattr(server.uvicorn, "run", lambda *a, **k: None)

    server.main()

    args, kwargs = calls["register"]
    assert args[0] == server._AGENT_ID
    assert kwargs == {
        "entry": server.SPEC.entry, "role": server.SPEC.role, "focus": server.SPEC.focus,
        "tiers": [{"tier": "light", "id": "haiku", "use_for": "quick"}],
        "efforts": ["off", "low"],
        "tool_allow": list(server.SPEC.tools.allow),
        "delegable": server.SPEC.delegable,
    }
    assert calls["deregister"] == server._AGENT_ID


def test_laya_main_serves_health_while_warming_without_an_upstream_connection(monkeypatch):
    from src.providers.decision import provider

    calls = []
    monkeypatch.setattr(server.agent_config, "PROVIDER_ID", "decision")
    monkeypatch.setattr(server, "_OWN_TIERS", [])
    import asyncio
    import threading
    from contextlib import asynccontextmanager

    import httpx

    warmed, serving = threading.Event(), threading.Event()

    def prepare():
        calls.append("warm")
        warmed.set()
        serving.wait(timeout=2)

    @asynccontextmanager
    async def no_remote_registration():
        yield

    def serve(app, **kwargs):
        async def check():
            async with app.router.lifespan_context(app):
                assert await asyncio.to_thread(warmed.wait, 2)
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                             base_url="http://legion") as client:
                    assert (await client.get("/health")).json() == {"status": "ok"}
                calls.append("serve")
                serving.set()

        asyncio.run(check())

    monkeypatch.setattr(server, "_register_with_treasury", no_remote_registration)
    monkeypatch.setattr(provider, "prepare", prepare)

    def forbidden():
        raise AssertionError("Laya must not connect to tools")

    monkeypatch.setattr(server.mcp_upstream, "connect", forbidden)
    monkeypatch.setattr(server.mcp_upstream, "warn_unmatched_tool_globs", forbidden)
    monkeypatch.setattr(server.mcp_upstream, "close", forbidden)
    monkeypatch.setattr(server.agent_registry, "register", lambda *a, **k: calls.append("register"))
    monkeypatch.setattr(server.agent_registry, "deregister", lambda *a: calls.append("deregister"))
    monkeypatch.setattr(server.uvicorn, "run", serve)
    server.main()
    assert calls == ["warm", "serve", "register", "deregister"]


def test_laya_load_failure_does_not_register_an_unavailable_agent(monkeypatch):
    from src.providers.decision import provider

    monkeypatch.setattr(server.agent_config, "PROVIDER_ID", "decision")

    def fail():
        raise RuntimeError("weights could not load")

    monkeypatch.setattr(provider, "prepare", fail)
    import asyncio
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def no_remote_registration():
        yield

    def serve(app, **kwargs):
        async def boot():
            async with app.router.lifespan_context(app):
                pass

        asyncio.run(boot())

    monkeypatch.setattr(server, "_register_with_treasury", no_remote_registration)
    monkeypatch.setattr(server.uvicorn, "run", serve)
    with patch.object(server.agent_registry, "register") as register:
        server.main()
        register.assert_not_called()


def test_registry_route_serves_the_registry_as_json():
    from starlette.testclient import TestClient

    agents = [{"role": "specialist", "id": "main", "label": "Main", "url": "http://10.0.0.5:9100/mcp", "entry": True}]
    defined = [{"id": "main", "label": "Main", "enabled": True}, {"id": "off", "label": "Off", "enabled": False}]
    with (
        patch("src.server.agent_registry.reload"),
        patch("src.server.agent_registry.all_agents", return_value=agents),
        patch("src.server.agent_registry.read_definitions", return_value=defined),
    ):
        response = TestClient(server.mcp.streamable_http_app()).get("/registry")

    assert response.status_code == 200
    assert response.json() == {"agents": agents, "defined": defined}


def test_agent_url_defaults_to_the_host_and_falls_back_to_loopback_for_bind_all():
    assert server._agent_url("10.0.0.5", 9100, None) == "http://10.0.0.5:9100/mcp"
    assert server._agent_url("0.0.0.0", 9100, None) == "http://127.0.0.1:9100/mcp"
    assert server._agent_url("0.0.0.0", 9100, "") == "http://127.0.0.1:9100/mcp"


def test_agent_url_uses_the_advertised_origin_and_adds_the_port_only_when_missing():
    assert server._agent_url("0.0.0.0", 9101, "http://10.0.0.5") == "http://10.0.0.5:9101/mcp"
    assert server._agent_url("0.0.0.0", 9101, "https://agents.example.com:8443/") == "https://agents.example.com:8443/mcp"


def test_agent_url_rejects_an_advertise_value_that_is_not_an_origin():
    for bad in ("10.0.0.5", "ftp://10.0.0.5", "http://10.0.0.5/mcp", "http://10.0.0.5?x=1"):
        try:
            server._agent_url("0.0.0.0", 9100, bad)
        except ValueError as error:
            assert "AI_AGENT_ADVERTISE_URL" in str(error)
        else:
            raise AssertionError(f"{bad!r} was accepted")


def test_ask_passes_model_tier_and_reports_the_resolution():
    async def _run():
        fake_result = ChatResult(
            response="ok", provider_id="anthropic", model="haiku", model_tier="light",
            model_note="heavy is not available for calc; ran on light",
        )
        with patch("src.server.agent_config.run_chat", new_callable=AsyncMock, return_value=fake_result) as fake_run_chat, \
             patch("src.server.agent_config.status", return_value={"model": "m", "context_window": 1}):
            result = await server.ask("q", model_tier="heavy")

        assert fake_run_chat.call_args.kwargs["model_tier"] == "heavy"
        assert result["model_tier"] == "light"
        assert result["model_note"] == "heavy is not available for calc; ran on light"
        assert result["agent_usage"][0]["model_tier"] == "light"

    asyncio.run(_run())


def test_ask_without_a_tier_adds_no_tier_keys():
    async def _run():
        with patch("src.server.agent_config.run_chat", new_callable=AsyncMock, return_value=ChatResult(response="hi")) as fake_run_chat, \
             patch("src.server.agent_config.status", return_value={"model": "m", "context_window": 1}):
            result = await server.ask("q")

        assert "model_tier" not in fake_run_chat.call_args.kwargs
        assert "model_tier" not in result and "model_note" not in result
        assert "model_tier" not in result["agent_usage"][0]

    asyncio.run(_run())


def test_ask_reports_the_tier_models_context_window_only_when_tiered():
    async def _run():
        tiered = ChatResult(response="ok", provider_id="anthropic", model="some-model", model_tier="light")
        plain = ChatResult(response="ok", provider_id="anthropic", model="some-model")
        with patch("src.server.agent_config.run_chat", new_callable=AsyncMock, side_effect=[tiered, plain]), \
             patch("src.server.agent_config.status", return_value={"model": "m", "context_window": 1}), \
             patch("src.server.context_window_for", return_value=777) as fake_window:
            with_tier = await server.ask("q", model_tier="light")
            without = await server.ask("q")

        fake_window.assert_called_once_with("some-model")
        assert with_tier["context_window"] == 777
        assert without["context_window"] == 1

    asyncio.run(_run())



def test_the_ask_tool_has_no_enabled_extensions_argument():
    tools = asyncio.run(server.mcp.list_tools())
    ask = next(tool for tool in tools if tool.name == "ask")
    assert "enabled_extensions" not in ask.input_schema["properties"]
    assert "private_extensions" in ask.input_schema["properties"]
