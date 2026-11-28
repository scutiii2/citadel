"""anthropic_provider.py tests: schema reshaping, availability checks, the
rate-limit -> cooldown path, and the cancellation checkpoint - mirroring
chat_app's own (now-migrated) test_llm_providers.py convention: no real
Anthropic call happens here, run_chat's SDK client is always mocked.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest

from src.providers import cancellation, cooldown, token_limits
from src.providers.base_provider import ChatCancelled
from src.agents.agent_spec import RosterEntry
from src.providers.language import anthropic_provider

ROSTER = [RosterEntry("openai-agent", "OpenAI Agent", "second opinion")]


@pytest.fixture(autouse=True)
def _no_roster():
    with patch("src.providers.language.anthropic_provider.agent_routing.roster_for", new_callable=AsyncMock, return_value=[]):
        yield


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch, tmp_path):
    # has_api_key()/get_client() are gateway-aware (see AI_AGENT_GATEWAY),
    # so a developer's real .env pointing it at a non-default
    # gateway (e.g. "openrouter") must not leak into these tests, which
    # assume the default "claude" gateway's CLAUDE_API_KEY semantics.
    monkeypatch.delenv("AI_AGENT_GATEWAY", raising=False)
    cooldown.reset()
    from src.providers import llm_options
    llm_options.reset_cache()
    yield
    cooldown.reset()
    llm_options.reset_cache()


def _fake_tool():
    return SimpleNamespace(
        name="get_status_tool",
        description="Get the status of a resource.",
        input_schema={"type": "object", "properties": {"resource_id": {"type": "string"}}},
    )


@pytest.mark.parametrize("agent_limit,expected", [(None, 777), (2500, 2500)])
def test_run_interpret_uses_agent_output_cap_or_shared_default(monkeypatch, agent_limit, expected):
    from src.agents.agent_spec import LlmSpec
    from src.providers.llm_options import LlmOptions
    monkeypatch.setenv("CLAUDE_API_KEY", "sk-test")
    response = SimpleNamespace(content=[], usage=_usage())
    client = SimpleNamespace(messages=SimpleNamespace(create=Mock(return_value=response)))
    with patch("src.providers.language.anthropic_provider._get_sync_client", return_value=client), \
         patch("src.providers.language.anthropic_provider.token_limits.max_output_tokens", return_value=777), \
         patch("src.providers.language.anthropic_provider.llm_options.for_provider", return_value=LlmOptions(
             "anthropic", "context-summarizer", LlmSpec(provider="anthropic", max_tokens=agent_limit))):
        anthropic_provider.run_interpret("hello")

    assert client.messages.create.call_args.kwargs["max_tokens"] == expected


def test_run_interpret_rejects_context_before_calling_anthropic(monkeypatch):
    monkeypatch.setenv("CLAUDE_API_KEY", "sk-test")
    client = SimpleNamespace(messages=SimpleNamespace(create=Mock()))
    with patch("src.providers.language.anthropic_provider._get_sync_client", return_value=client), \
         patch("src.providers.language.anthropic_provider.token_limits.enforce_context_limit", side_effect=token_limits.ContextLimitError("too large")):
        with pytest.raises(token_limits.ContextLimitError):
            anthropic_provider.run_interpret("hello")

    client.messages.create.assert_not_called()


def test_tool_schemas_use_input_schema_shape():
    with patch("src.providers.language.anthropic_provider.list_tools", return_value=[_fake_tool()]):
        schemas = anthropic_provider._tool_schemas()

    schemas = [s for s in schemas if s["name"] != "update_plan"]
    assert schemas == [
        {
            "name": "get_status_tool",
            "description": "Get the status of a resource.",
            "input_schema": {"type": "object", "properties": {"resource_id": {"type": "string"}}},
            "display_label": None,
        }
    ]


def test_tool_schemas_includes_delegate_tool_when_available():
    with patch("src.providers.language.anthropic_provider.list_tools", return_value=[]), \
         patch("src.providers.language.anthropic_provider.delegation.tool_description", return_value="delegate away"):
        schemas = anthropic_provider._tool_schemas(roster=ROSTER)

    schemas = [s for s in schemas if s["name"] != "update_plan"]
    assert schemas == [
        {
            "name": "delegate_to_agent",
            "description": "delegate away",
            "input_schema": anthropic_provider.delegation.tool_parameters(ROSTER),
            "display_label": None,
        }
    ]


def test_tool_schemas_excludes_delegate_tool_when_unavailable():
    with patch("src.providers.language.anthropic_provider.list_tools", return_value=[]):
        schemas = anthropic_provider._tool_schemas()

    schemas = [s for s in schemas if s["name"] != "update_plan"]
    assert schemas == []


def test_dispatch_routes_delegate_calls_to_delegation_and_others_to_call_tool():
    with patch("src.providers.language.anthropic_provider.delegation.call", return_value="delegated answer") as fake_delegate, \
         patch("src.providers.language.anthropic_provider.call_tool", return_value="tool result") as fake_call_tool:
        delegate_result = anthropic_provider._dispatch(
            "delegate_to_agent", {"agent_id": "openai-agent", "question": "hi"}, depth=1
        )
        other_result = anthropic_provider._dispatch("get_status_tool", {"resource_id": "x"}, depth=1)

    fake_delegate.assert_called_once_with("openai-agent", "hi", 1)
    fake_call_tool.assert_called_once_with("get_status_tool", {"resource_id": "x"})
    assert delegate_result == "delegated answer"
    assert other_result == "tool result"


def test_dispatch_forwards_model_tier_to_delegation():
    with patch("src.providers.language.anthropic_provider.delegation.call", return_value="ok") as fake_delegate:
        anthropic_provider._dispatch(
            "delegate_to_agent", {"agent_id": "openai-agent", "question": "hi", "model_tier": "light"}, depth=1
        )

    fake_delegate.assert_called_once_with("openai-agent", "hi", 1, model_tier="light")


def test_has_api_key_means_saved_in_the_gateway(monkeypatch):
    from src.providers import gateway_client
    monkeypatch.setattr(gateway_client, "is_saved", lambda gateway: gateway == "claude")
    assert anthropic_provider.has_api_key() is True
    assert anthropic_provider.has_api_key("claude") is True
    assert anthropic_provider.has_api_key("openrouter") is False


def test_not_available_when_the_gateway_is_not_saved(monkeypatch):
    from src.providers import gateway_client
    monkeypatch.setattr(gateway_client, "is_saved", lambda gateway: False)
    assert anthropic_provider.is_available() is False


def test_is_available_false_during_cooldown_even_with_key(monkeypatch):
    monkeypatch.setenv("CLAUDE_API_KEY", "sk-ant-test")
    assert anthropic_provider.is_available() is True

    cooldown.start_cooldown("anthropic:claude", seconds=30)
    assert anthropic_provider.is_available() is False


def test_rate_limit_error_starts_a_cooldown(monkeypatch):
    from src.providers.gateway_client import GatewayCallError

    monkeypatch.setenv("CLAUDE_API_KEY", "sk-ant-test")
    error = GatewayCallError(429, "gateway_rate_limit", "rate limited", kind="rate_limit", retry_after=5.0)

    fake_client = SimpleNamespace(messages=SimpleNamespace(stream=Mock(side_effect=error)))
    with patch("src.providers.language.anthropic_provider._get_client", return_value=fake_client), \
         patch("src.providers.language.anthropic_provider.list_tools", return_value=[]):
        with pytest.raises(GatewayCallError):
            asyncio.run(anthropic_provider.run_chat("hello", []))

    assert cooldown.is_in_cooldown("anthropic:claude") is True
    assert cooldown.seconds_remaining("anthropic:claude") <= 5


def _usage(input_tokens=10, output_tokens=5):
    return SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)


def _fake_async_iter(items):
    async def gen():
        for item in items:
            yield item
    return gen()


def _stream_cm(text_chunks, final_message=None, input_tokens=1, output_tokens=1):
    """A fake `client.messages.stream(...)` context manager - every run_chat
    round streams via `async with client.messages.stream(...)`. `final_message`
    is what get_final_message() returns (stop_reason/content/usage)."""
    if final_message is None:
        final_message = SimpleNamespace(
            usage=_usage(input_tokens, output_tokens), stop_reason="end_turn", content=[],
        )
    stream = SimpleNamespace(
        text_stream=_fake_async_iter(text_chunks),
        get_final_message=AsyncMock(return_value=final_message),
    )
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=stream)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm


def test_run_chat_dispatches_a_delegate_tool_use_block_through_delegation(monkeypatch):
    monkeypatch.setenv("CLAUDE_API_KEY", "sk-ant-test")

    tool_use_block = SimpleNamespace(
        type="tool_use", id="call-1", name="delegate_to_agent",
        input={"agent_id": "openai-agent", "question": "sub-question"},
    )
    round_one = SimpleNamespace(
        usage=_usage(), stop_reason="tool_use", content=[tool_use_block],
    )
    round_two = SimpleNamespace(usage=_usage(), stop_reason="end_turn", content=[])

    fake_client = SimpleNamespace(
        messages=SimpleNamespace(
            stream=Mock(side_effect=[_stream_cm([], round_one), _stream_cm(["final answer"], round_two)]),
        )
    )
    with patch("src.providers.language.anthropic_provider._get_client", return_value=fake_client), \
         patch("src.providers.language.anthropic_provider.list_tools", return_value=[]), \
         patch("src.providers.language.anthropic_provider.agent_routing.roster_for", new_callable=AsyncMock, return_value=ROSTER), \
         patch("src.providers.language.anthropic_provider.delegation.call", return_value="the sub-agent's answer") as fake_delegate:
        result = asyncio.run(anthropic_provider.run_chat("hello", [], depth=1))

    fake_delegate.assert_called_once_with("openai-agent", "sub-question", 1)
    assert result.response == "final answer"
    assert result.tools_used == ["delegate_to_agent"]
    assert result.tool_calls[0].result == "the sub-agent's answer"


def test_run_chat_shows_a_failed_delegation_the_same_way_as_a_failed_tool_call(monkeypatch):
    monkeypatch.setenv("CLAUDE_API_KEY", "sk-ant-test")

    tool_use_block = SimpleNamespace(
        type="tool_use", id="call-1", name="delegate_to_agent",
        input={"agent_id": "nope", "question": "sub-question"},
    )
    round_one = SimpleNamespace(usage=_usage(), stop_reason="tool_use", content=[tool_use_block])
    round_two = SimpleNamespace(usage=_usage(), stop_reason="end_turn", content=[])

    fake_client = SimpleNamespace(
        messages=SimpleNamespace(
            stream=Mock(side_effect=[_stream_cm([], round_one), _stream_cm(["ok I tried"], round_two)]),
        )
    )
    with patch("src.providers.language.anthropic_provider._get_client", return_value=fake_client), \
         patch("src.providers.language.anthropic_provider.list_tools", return_value=[]), \
         patch("src.providers.language.anthropic_provider.agent_routing.roster_for", new_callable=AsyncMock, return_value=ROSTER), \
         patch("src.providers.language.anthropic_provider.delegation.call", side_effect=ValueError("unknown agent_id 'nope'")):
        result = asyncio.run(anthropic_provider.run_chat("hello", [], depth=1))

    assert "Tool 'delegate_to_agent' failed: unknown agent_id 'nope'" in result.tool_calls[0].result


def test_run_interpret_works_with_a_plain_synchronous_client_no_await_needed(monkeypatch):
    # run_interpret's own client.messages.create(...) call is a plain,
    # non-`await`ed call - it must go through _get_sync_client(), not
    # run_chat's _get_client() (which now returns an AsyncAnthropic and
    # would hand this call site an unawaited coroutine instead of a
    # response). This fake client is deliberately a plain Mock/MagicMock,
    # not an AsyncMock - if run_interpret ever started calling
    # _get_client() (or otherwise expected an awaitable) again, `response`
    # below would be a MagicMock's return value passed straight into
    # `response.content`/`response.usage`, which would raise, not silently
    # pass.
    text_block = SimpleNamespace(type="text", text="the interpreted answer")
    fake_response = MagicMock(content=[text_block], usage=_usage(input_tokens=7, output_tokens=3))
    fake_client = Mock()
    fake_client.messages.create = Mock(return_value=fake_response)

    with patch("src.providers.language.anthropic_provider._get_sync_client", return_value=fake_client) as fake_get_sync_client, \
         patch("src.providers.language.anthropic_provider._get_client") as fake_get_client:
        result = anthropic_provider.run_interpret("summarize this")

    fake_get_sync_client.assert_called_once()
    fake_get_client.assert_not_called()
    fake_client.messages.create.assert_called_once()
    assert result.response == "the interpreted answer"
    assert result.total_tokens == 10
    assert result.context_tokens == 7
    assert result.provider_id == anthropic_provider.PROVIDER_ID


def test_run_chat_raises_chat_cancelled_before_any_api_call_when_already_cancelled(monkeypatch):
    monkeypatch.setenv("CLAUDE_API_KEY", "sk-ant-test")
    cancellation.cancel("req-1")

    async def _fail_if_called(**_):
        raise AssertionError("the API must not be called once cancellation is flagged")

    fake_client = SimpleNamespace(messages=SimpleNamespace(create=_fail_if_called))
    with patch("src.providers.language.anthropic_provider._get_client", return_value=fake_client), \
         patch("src.providers.language.anthropic_provider.list_tools", return_value=[]):
        with pytest.raises(ChatCancelled):
            asyncio.run(anthropic_provider.run_chat("hello", [], request_id="req-1"))

    cancellation.clear("req-1")


def test_run_chat_recovers_text_from_final_message(monkeypatch):
    final = SimpleNamespace(usage=_usage(), stop_reason="end_turn", content=[
        SimpleNamespace(type="thinking", thinking="private reasoning"),
        SimpleNamespace(type="text", text="Recovered answer"),
    ])
    client = SimpleNamespace(messages=SimpleNamespace(stream=Mock(return_value=_stream_cm([], final))))
    events = []
    async def emit(event):
        events.append(event)
    with patch.object(anthropic_provider, "_get_client", return_value=client), \
         patch.object(anthropic_provider, "list_tools", return_value=[]):
        result = asyncio.run(anthropic_provider.run_chat("hello", [], on_event=emit))

    assert result.response == "Recovered answer"
    assert {"type": "token", "text": "Recovered answer"} in events
    assert client.messages.stream.call_count == 1
    assert "private reasoning" not in str(events)


def test_run_chat_retries_empty_answer_once_preserving_usage(monkeypatch, caplog):
    empty = SimpleNamespace(usage=_usage(10, 5), stop_reason="end_turn", content=[])
    client = SimpleNamespace(messages=SimpleNamespace(stream=Mock(side_effect=[
        _stream_cm(["  "], empty), _stream_cm(["Recovered answer"], input_tokens=3, output_tokens=2),
    ])))
    events = []
    async def emit(event):
        events.append(event)
    with patch.object(anthropic_provider, "_get_client", return_value=client), \
         patch.object(anthropic_provider, "list_tools", return_value=[]):
        result = asyncio.run(anthropic_provider.run_chat("private question", [], on_event=emit))

    assert result.response == "Recovered answer"
    assert result.total_tokens == 20
    assert client.messages.stream.call_count == 2
    assert {"type": "token_reset"} in events
    assert "stop_reason=end_turn" in caplog.text
    assert "private question" not in caplog.text


@pytest.mark.parametrize("reason", ["end_turn", "max_tokens", "refusal"])
def test_run_chat_never_returns_blank_after_empty_recovery(monkeypatch, caplog, reason):
    final = SimpleNamespace(usage=_usage(), stop_reason=reason, content=[
        SimpleNamespace(type="thinking", thinking="private reasoning"),
    ])
    client = SimpleNamespace(messages=SimpleNamespace(stream=Mock(side_effect=[
        _stream_cm([], final), _stream_cm([], final),
    ])))
    events = []
    async def emit(event):
        events.append(event)
    with patch.object(anthropic_provider, "_get_client", return_value=client), \
         patch.object(anthropic_provider, "list_tools", return_value=[]):
        result = asyncio.run(anthropic_provider.run_chat("hello", [], on_event=emit))

    assert result.response.strip()
    # Refusals must be reported without retrying to get around them.
    assert client.messages.stream.call_count == (1 if reason == "refusal" else 2)
    assert events[-1] == {"type": "token", "text": result.response}
    assert f"stop_reason={reason}" in caplog.text
    assert "thinking" in caplog.text
    assert "private reasoning" not in caplog.text
    if reason == "max_tokens":
        assert "output limit" in result.response


def test_empty_answer_recovery_preserves_completed_tool_work(monkeypatch):
    tool = SimpleNamespace(type="tool_use", id="saved-call", name="save_file", input={})
    first = SimpleNamespace(usage=_usage(), stop_reason="tool_use", content=[tool])
    client = SimpleNamespace(messages=SimpleNamespace(stream=Mock(side_effect=[
        _stream_cm([], first), _stream_cm([]), _stream_cm(["File saved"]),
    ])))
    with patch.object(anthropic_provider, "_get_client", return_value=client), \
         patch.object(anthropic_provider, "list_tools", return_value=[]), \
         patch.object(anthropic_provider, "_dispatch", return_value="saved") as dispatch:
        result = asyncio.run(anthropic_provider.run_chat("save a file", []))

    dispatch.assert_called_once_with("save_file", {}, 0)
    assert result.response == "File saved"
    assert result.tools_used == ["save_file"]
    recovery_messages = client.messages.stream.call_args.kwargs["messages"]
    assert any(message["role"] == "user" and isinstance(message["content"], list)
               and message["content"][0]["tool_use_id"] == "saved-call" for message in recovery_messages)


@pytest.mark.parametrize("limits", [{"max_tool_rounds": 1}, {"max_turn_tokens": 15}])
def test_empty_answer_recovery_respects_turn_budgets(monkeypatch, limits):
    from src.agents.agent_spec import LlmSpec
    from src.providers.llm_options import LlmOptions

    final = SimpleNamespace(usage=_usage(), stop_reason="end_turn", content=[])
    client = SimpleNamespace(messages=SimpleNamespace(stream=Mock(return_value=_stream_cm([], final))))
    options = LlmOptions("anthropic", "test", LlmSpec(provider="anthropic", **limits))
    with patch.object(anthropic_provider, "_get_client", return_value=client), \
         patch.object(anthropic_provider, "list_tools", return_value=[]), \
         patch.object(anthropic_provider.llm_options, "for_provider", return_value=options):
        result = asyncio.run(anthropic_provider.run_chat("hello", []))

    assert result.response.strip()
    assert result.total_tokens == 15
    assert client.messages.stream.call_count == 1


def test_run_chat_sends_agent_llm_options_and_retries_without_a_rejected_one(monkeypatch):
    from src.agents import agent_spec
    from src.agents.agent_spec import AgentSpec, LlmSpec
    from src.providers.gateway_client import GatewayCallError
    from src.providers import llm_options

    monkeypatch.setenv("CLAUDE_API_KEY", "sk-ant-test")
    spec = AgentSpec(id="calc", label="Calculator", port=9103,
                     llm=LlmSpec(provider="anthropic", temperature=0.0, max_tokens=321, max_tool_rounds=2))
    monkeypatch.setattr(agent_spec, "_current", spec)
    llm_options.reset_cache()

    # The gateway reports a provider's 400 as a 422 without a kind.
    rejected = GatewayCallError(422, "invalid_request", "temperature is not supported")

    class _RejectingCM:
        async def __aenter__(self):
            raise rejected

        async def __aexit__(self, *exc):
            return False

    stream = Mock(side_effect=[_RejectingCM(), _stream_cm(["ok"])])
    fake_client = SimpleNamespace(messages=SimpleNamespace(stream=stream))
    with patch("src.providers.language.anthropic_provider._get_client", return_value=fake_client),          patch("src.providers.language.anthropic_provider.list_tools", return_value=[]):
        result = asyncio.run(anthropic_provider.run_chat("hello", []))

    assert result.response == "ok"
    first, second = stream.call_args_list
    assert first.kwargs["extra_body"] == {"temperature": 0.0}
    assert "temperature" not in first.kwargs
    assert first.kwargs["max_tokens"] == 321
    assert "extra_body" not in second.kwargs


@pytest.mark.parametrize("rejected", [False, True])
def test_output_limit_retry_lowers_effort_unless_the_model_refuses_it(monkeypatch, rejected):
    from src.agents.agent_spec import LlmSpec
    from src.providers.gateway_client import GatewayCallError
    from src.providers.llm_options import LlmOptions

    class _RejectingCM:
        async def __aenter__(self):
            raise GatewayCallError(422, "invalid_request", "output_config is not supported")

        async def __aexit__(self, *exc):
            return False

    cut = SimpleNamespace(usage=_usage(), stop_reason="max_tokens", content=[])
    rounds = [_stream_cm([], cut), *([_RejectingCM()] if rejected else []), _stream_cm(["Done"])]
    stream = Mock(side_effect=rounds)
    options = LlmOptions("anthropic", "test", LlmSpec(provider="anthropic"))
    with patch.object(anthropic_provider, "_get_client",
                      return_value=SimpleNamespace(messages=SimpleNamespace(stream=stream))), \
         patch.object(anthropic_provider, "list_tools", return_value=[]), \
         patch.object(anthropic_provider.llm_options, "for_provider", return_value=options):
        result = asyncio.run(anthropic_provider.run_chat("hello", []))

    assert result.response == "Done" and not result.no_answer
    assert "output_config" not in stream.call_args_list[0].kwargs
    assert stream.call_args_list[1].kwargs["output_config"] == {"effort": "low"}
    if rejected:
        assert "output_config" not in stream.call_args_list[2].kwargs


def test_unanswered_turn_is_marked(monkeypatch):
    cut = SimpleNamespace(usage=_usage(), stop_reason="max_tokens", content=[])
    client = SimpleNamespace(messages=SimpleNamespace(stream=Mock(side_effect=[
        _stream_cm([], cut), _stream_cm([], cut)])))
    with patch.object(anthropic_provider, "_get_client", return_value=client), \
         patch.object(anthropic_provider, "list_tools", return_value=[]):
        result = asyncio.run(anthropic_provider.run_chat("hello", []))

    assert result.no_answer and "output limit" in result.response
