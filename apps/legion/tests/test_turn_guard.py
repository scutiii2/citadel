"""Turn guards prevent further billed rounds and repeated tool execution."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agents import agent_spec
from src.providers.language import anthropic_provider, openai_provider
from src.providers import llm_options
from tests.test_anthropic_provider_streaming import _round_cm
from tests.test_openai_provider import _fake_stream


@pytest.mark.parametrize("provider", [anthropic_provider, openai_provider])
@pytest.mark.parametrize("reason", ["tokens", "cached", "repeat", "time", "numbered", "lookalike"])
def test_provider_stops_before_executing_more_tools(monkeypatch, caplog, provider, reason):
    llm_options.reset_cache()
    monkeypatch.setattr(provider.token_limits, "_config", None)
    original = agent_spec.current()
    from dataclasses import replace
    limits = {"tokens": {"max_turn_tokens": 15}, "cached": {"max_turn_tokens": 50},
              "time": {"max_turn_seconds": 0.01}}.get(reason, {})
    monkeypatch.setattr(agent_spec, "current", lambda: replace(original, llm=agent_spec.LlmSpec(provider=provider.PROVIDER_ID, **limits)))
    monkeypatch.setattr(provider.agent_routing, "roster_for", AsyncMock(return_value=[]))
    monkeypatch.setattr(provider, "_tool_schemas", lambda *args: [])
    executed = []
    def dispatch(name, args, depth):
        executed.append(args)
        if reason in ("numbered", "lookalike"):
            text = "[1004] DEP_AUTH_REJECTED treasury rejected the service token"
            if reason == "numbered":
                from src.tools.mcp_client.mcp_upstream import NumberedFailureText
                return NumberedFailureText(text)
            return text
        return "ok"

    monkeypatch.setattr(provider, "_dispatch", dispatch)
    client = MagicMock()
    rounds = []
    for index in range(4):
        arguments = {"b": 2, "a": 1} if index % 2 else {"a": 1, "b": 2}
        if provider is anthropic_provider:
            call = SimpleNamespace(type="tool_use", id=str(index), name="read", input=arguments)
            response = SimpleNamespace(stop_reason="tool_use", content=[call], usage=SimpleNamespace(input_tokens=10, output_tokens=5))
            if reason == "cached":
                response.usage.cache_read_input_tokens = 100
            rounds.append(_round_cm([], response))
        else:
            call = SimpleNamespace(type="function_call", call_id=str(index), name="read", arguments=json.dumps(arguments), model_dump=lambda **kwargs: {})
            response = SimpleNamespace(output=[call], output_text="", usage=SimpleNamespace(total_tokens=15, input_tokens=10, output_tokens=5))
            if reason == "cached":
                from src.providers.language.openai_gateway_shim import response as gateway_response
                response = gateway_response({
                    "content": [{"type": "tool_call", "id": str(index), "name": "read", "arguments": arguments}],
                    "usage": {"input_tokens": 110, "output_tokens": 5, "cached_input_tokens": 100},
                })
            rounds.append(_fake_stream([], response))
    stream = client.messages.stream if provider is anthropic_provider else client.responses.stream
    stream.side_effect = rounds
    if reason == "time":
        async def slow_enter():
            await asyncio.sleep(1)
        rounds[0].__aenter__.side_effect = slow_enter
    monkeypatch.setattr(provider, "_get_client", lambda: client)
    events = []
    async def emit(event):
        events.append(event)
    if reason == "time":
        from src.providers import cancellation
        cancellation.link("budgeted-turn", "budgeted-child")
    try:
        result = asyncio.run(provider.run_chat("go", [], request_id="budgeted-turn", on_event=emit))
        counts = {"cached": 1, "repeat": 2, "numbered": 1, "lookalike": 2}
        messages = {"tokens": "token budget", "cached": "token budget", "repeat": "repeated", "time": "time budget",
                    "numbered": "1004", "lookalike": "repeated"}
        assert len(executed) == counts.get(reason, 0)
        assert messages[reason] in result.response.lower()
        expected_reason = {"tokens": "token budget", "cached": "token budget", "repeat": "repeated tool call",
                           "time": "time budget", "numbered": "non-retryable tool failure",
                           "lookalike": "repeated tool call"}[reason]
        warnings = [record.getMessage() for record in caplog.records if record.name == provider.__name__]
        assert warnings == [f"Agent {original.id}: stopped without answer: {expected_reason}"]
        if reason == "cached":
            assert stream.call_count == 3
            assert (result.total_tokens, result.input_tokens, result.output_tokens) == (345, 330, 15)
        if reason in ("repeat", "time"):
            assert stream.call_count == (3 if reason == "repeat" else 1)
        if reason == "numbered":
            assert any(event.get("ok") is False and "1004" in event.get("result", "") for event in events)
        assert events[-1] == {"type": "token", "text": result.response}
        if reason == "time":
            assert cancellation.is_cancelled("budgeted-child")
    finally:
        llm_options.reset_cache()
        from src.providers import cancellation
        cancellation.clear("budgeted-child")
        cancellation.clear("budgeted-turn")


@pytest.mark.parametrize("provider", [anthropic_provider, openai_provider])
def test_provider_returns_finished_answer_over_budget(monkeypatch, provider):
    from src.providers.llm_options import LlmOptions

    options = LlmOptions(provider.PROVIDER_ID, "test", agent_spec.LlmSpec(
        provider=provider.PROVIDER_ID, max_turn_tokens=14,
    ))
    monkeypatch.setattr(provider.llm_options, "for_provider", lambda _: options)
    monkeypatch.setattr(provider, "_tool_schemas", lambda *args: [])
    monkeypatch.setattr(provider.agent_routing, "roster_for", AsyncMock(return_value=[]))
    client = MagicMock()
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, total_tokens=15)
    if provider is anthropic_provider:
        answer = SimpleNamespace(type="text", text="Finished answer")
        stream = client.messages.stream
        stream.return_value = _round_cm([], SimpleNamespace(stop_reason="end_turn", content=[answer], usage=usage))
    else:
        stream = client.responses.stream
        stream.return_value = _fake_stream([], SimpleNamespace(output=[], output_text="Finished answer", usage=usage))
    monkeypatch.setattr(provider, "_get_client", lambda: client)

    result = asyncio.run(provider.run_chat("go", []))

    assert result.response == "Finished answer"
    assert result.total_tokens == 15
    assert stream.call_count == 1


@pytest.mark.parametrize("provider", [anthropic_provider, openai_provider])
@pytest.mark.parametrize("limit", ["round", "tokens"])
@pytest.mark.parametrize("final", ["answer", "empty", "failure"])
def test_limit_uses_one_tool_free_final_call(monkeypatch, caplog, provider, limit, final):
    from src.providers.llm_options import LlmOptions
    from src.providers.language.anthropic_gateway_shim import response_message
    from src.providers.language.openai_gateway_shim import response as openai_response

    spec = agent_spec.LlmSpec(provider=provider.PROVIDER_ID, max_tool_rounds=1 if limit == "round" else 3,
                              max_turn_tokens=25 if limit == "tokens" else 1000)
    monkeypatch.setattr(provider.llm_options, "for_provider", lambda _: LlmOptions(provider.PROVIDER_ID, "test", spec))
    monkeypatch.setattr(provider.agent_routing, "roster_for", AsyncMock(return_value=[]))
    schema = ({"name": "read", "input_schema": {"type": "object"}, "display_label": None}
              if provider is anthropic_provider else
              {"type": "function", "name": "read", "parameters": {"type": "object"}, "display_label": None})
    monkeypatch.setattr(provider, "_tool_schemas", lambda *args: [schema.copy()])
    executed = []
    monkeypatch.setattr(provider, "_dispatch", lambda name, args, depth: executed.append(args) or "found")
    client = MagicMock()
    monkeypatch.setattr(provider, "_get_client", lambda: client)
    def reply(call=False, text=""):
        content = ([{"type": "tool_call", "id": "c", "name": "read", "arguments": {}}] if call
                   else ([{"type": "text", "text": text}] if text else []))
        data = {"content": content, "stop_reason": "tool_call" if call else "end",
                "usage": {"input_tokens": 10, "output_tokens": 5}}
        return response_message(data) if provider is anthropic_provider else openai_response(data)
    def stream(response):
        return _round_cm([], response) if provider is anthropic_provider else _fake_stream([], response)
    stream_mock = client.messages.stream if provider is anthropic_provider else client.responses.stream
    rounds = [stream(reply(call=True))]
    if limit == "tokens":
        rounds.append(stream(reply(call=True)))
    rounds.append(RuntimeError("final failed") if final == "failure" else stream(reply(text="partial" if final == "answer" else "")))
    stream_mock.side_effect = rounds
    result = asyncio.run(provider.run_chat("go", []))
    assert len(executed) == 1
    assert stream_mock.call_count == (3 if limit == "tokens" else 2)
    kwargs = stream_mock.call_args.kwargs
    assert kwargs["tool_choice"] == ({"type": "none"} if provider is anthropic_provider else "none")
    assert kwargs["tools"]
    reason = "token budget" if limit == "tokens" else "tool-round limit"
    suffix = f"{reason} forced final answer" if final == "answer" else f"stopped without answer: {reason}"
    warnings = [record.getMessage() for record in caplog.records if record.name == provider.__name__]
    expected = [f"Agent {agent_spec.current().id}: {suffix}"]
    if final == "failure":
        expected.insert(0, f"Agent {agent_spec.current().id}: forced final call failed: RuntimeError")
    assert warnings == expected
    assert "final failed" not in caplog.text
    if final == "answer":
        assert not result.no_answer and "partial" in result.response and "may be incomplete" in result.response
        assert ("token budget" if limit == "tokens" else "tool-round limit") in result.response
    else:
        assert result.no_answer and "Stopped" in result.response if limit == "tokens" else result.no_answer


def test_openai_final_call_with_no_tools_passes_gateway_contract(monkeypatch):
    from src.gateway.conversation.contract import parse_request
    from src.providers.language.openai_gateway_shim import request_body, response
    from src.providers.llm_options import LlmOptions
    from tests.gateway.conversation.helpers import LIMITS

    spec = agent_spec.LlmSpec(provider="openai", max_tool_rounds=1)
    monkeypatch.setattr(openai_provider.llm_options, "for_provider", lambda _: LlmOptions("openai", "test", spec))
    monkeypatch.setattr(openai_provider.agent_routing, "roster_for", AsyncMock(return_value=[]))
    monkeypatch.setattr(openai_provider, "_tool_schemas", lambda *args: [])
    monkeypatch.setattr(openai_provider, "_dispatch", lambda *args: "result")
    client = MagicMock()
    monkeypatch.setattr(openai_provider, "_get_client", lambda: client)
    replies = iter([
        response({"content": [{"type": "tool_call", "id": "c", "name": "read", "arguments": {}}]}),
        response({"content": [{"type": "text", "text": "answer"}]}),
    ])
    def stream(**kwargs):
        parse_request(request_body("gpt", kwargs), LIMITS)
        return _fake_stream([], next(replies))
    client.responses.stream.side_effect = stream
    result = asyncio.run(openai_provider.run_chat("question", []))
    assert not result.no_answer and "answer" in result.response
    assert client.responses.stream.call_count == 2


def test_agent_accepts_turn_caps(tmp_path):
    path = tmp_path / "bounded.json"
    path.write_text(json.dumps({"role": "specialist", "port": 9103, "llm": {"provider": "openai", "max_turn_tokens": 1000, "max_turn_seconds": 2.5}}))
    spec = agent_spec.load_file(path)
    assert spec.llm.max_turn_tokens == 1000
    assert spec.llm.max_turn_seconds == 2.5


@pytest.mark.parametrize("key,value", [("max_turn_tokens", 0), ("max_turn_tokens", True), ("max_turn_tokens", 1.5), ("max_turn_seconds", 0), ("max_turn_seconds", True), ("max_turn_seconds", float("inf"))])
def test_agent_rejects_invalid_turn_caps(tmp_path, key, value):
    path = tmp_path / "bounded.json"
    path.write_text(json.dumps({"role": "specialist", "port": 9103, "llm": {"provider": "openai", key: value}}))
    with pytest.raises(agent_spec.AgentSpecError, match=key):
        agent_spec.load_file(path)

def test_a_non_retryable_failure_stops_the_same_call_from_repeating():
    import pytest
    from src.providers.turn_guard import TurnGuard, TurnStopped

    guard = TurnGuard()
    guard.check_call("stronghold__tool_ticket_getTicket", {"id": "t1"})
    guard.note_result("stronghold__tool_ticket_getTicket", {"id": "t1"}, "[1004] DEP_AUTH_REJECTED treasury rejected the service token")
    with pytest.raises(TurnStopped) as stopped:
        guard.check_call("stronghold__tool_ticket_getTicket", {"id": "t1"})
    assert "1004" in str(stopped.value)


def test_a_retryable_failure_does_not_block_a_retry():
    from src.providers.turn_guard import TurnGuard

    guard = TurnGuard()
    guard.note_result("t", {}, "[1002] DEP_UNAVAILABLE treasury unavailable")
    guard.check_call("t", {})  # must not raise


@pytest.mark.parametrize("text", [
    "[1002] DEP_UNAVAILABLE treasury unavailable",
    "[1003] DEP_TIMEOUT treasury timed out",
    "[1005] DEP_ERROR treasury returned an error",
])
def test_a_numbered_retry_can_repeat_under_the_turn_budget(text):
    from src.providers.turn_guard import TurnGuard

    guard = TurnGuard()
    for _ in range(4):
        guard.check_call("t", {})
        guard.note_result("t", {}, text)
