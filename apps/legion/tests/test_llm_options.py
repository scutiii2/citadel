"""llm_options.py tests: per-agent knobs become provider kwargs, and a
parameter the model rejects is dropped (once, with a warning)."""

from __future__ import annotations

import pytest

from src.agents.agent_spec import LlmSpec
from src.providers.llm_options import LlmOptions


def test_defaults_send_nothing_extra():
    options = LlmOptions("anthropic", "calc", LlmSpec(provider="anthropic"))
    assert options.extra_kwargs("m") == {}
    assert options.max_tokens(1000) == 1000
    assert options.max_tool_rounds(6) == 6


def test_anthropic_kwargs():
    llm = LlmSpec(provider="anthropic", temperature=0.0, reasoning_effort="high", max_tokens=4096, max_tool_rounds=3)
    options = LlmOptions("anthropic", "calc", llm)
    # The anthropic SDK has no temperature keyword, so it travels in extra_body.
    assert options.extra_kwargs("m") == {"extra_body": {"temperature": 0.0}, "output_config": {"effort": "high"}}
    assert options.max_tokens(1000) == 4096
    assert options.max_tool_rounds(6) == 3


def test_openai_kwargs():
    options = LlmOptions("openai", "calc", LlmSpec(provider="openai", temperature=0.7, reasoning_effort="low"))
    assert options.extra_kwargs("m") == {"temperature": 0.7, "reasoning": {"effort": "low"}}


@pytest.mark.parametrize("provider,reasoning_key", [("anthropic", "output_config"), ("openai", "reasoning")])
def test_drop_rejected_uses_the_options_sent_by_each_request(caplog, provider, reasoning_key):
    options = LlmOptions(provider, "calc", LlmSpec(provider=provider, temperature=0.5, reasoning_effort="high"))
    first = options.extra_kwargs("m")
    second = options.extra_kwargs("m")
    error = "Unsupported parameter: 'temperature' is not supported with this model."

    assert options.drop_rejected(error, "m", first) is True
    assert options.drop_rejected(error, "m", second) is True
    assert sum("rejected temperature" in record.message for record in caplog.records) == 1

    later = options.extra_kwargs("m")
    assert later == {reasoning_key: {"effort": "high"}}
    assert options.drop_rejected(error, "m", later) is False
    assert options.drop_rejected("messages: roles must alternate", "m", later) is False
    assert options.drop_rejected(f"{reasoning_key}: invalid", "m", later) is True
    assert options.extra_kwargs("m") == {}


def test_a_rejection_on_one_model_does_not_drop_the_option_for_another():
    options = LlmOptions("anthropic", "calc", LlmSpec(provider="anthropic", temperature=0.5, reasoning_effort="high"))

    sent = options.extra_kwargs("model-a")
    assert options.drop_rejected("temperature: not supported", "model-a", sent) is True

    assert options.extra_kwargs("model-a") == {"output_config": {"effort": "high"}}
    assert options.extra_kwargs("model-b") == {"extra_body": {"temperature": 0.5}, "output_config": {"effort": "high"}}
