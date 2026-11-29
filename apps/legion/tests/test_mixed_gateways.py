"""One gateway list per agent: a fallback takes over whatever protocol it speaks, in the middle of a turn too."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from src.agents import agent_spec
from src.providers import cooldown, gateway_failover, gateway_protocols, llm_config
from src.providers.language import anthropic_provider, openai_provider
from src.runtime import confidentiality
from tests.test_anthropic_provider import _stream_cm, _usage
from tests.test_gateway_failover import gateway_error

PROTOCOLS = {"omniroute": "anthropic", "gpt": "openai", "claude": "anthropic"}
LISTED = ("omniroute", "gpt", "claude")


@pytest.fixture(autouse=True)
def mixed_agent(monkeypatch):
    cooldown.reset()
    base = agent_spec.current()
    llm = replace(base.llm, provider="anthropic", gateway="omniroute", fallback_gateways=(
        agent_spec.GatewayChoice("gpt", None), agent_spec.GatewayChoice("claude", None)))
    monkeypatch.setattr(agent_spec, "_current", replace(base, llm=llm))
    monkeypatch.setattr(gateway_protocols, "protocol_of", lambda name, own: PROTOCOLS.get(name, own))
    monkeypatch.setenv("AI_AGENT_GATEWAY", "omniroute")  # what the supervisor pins from llm.gateway
    monkeypatch.setattr(gateway_failover, "read_section", lambda *args, **kwargs: {})
    for module in (anthropic_provider, openai_provider):
        monkeypatch.setattr(module, "has_api_key", lambda gateway=None: True)
    yield
    cooldown.reset()


@pytest.mark.parametrize("module", [anthropic_provider, openai_provider])
def test_every_listed_gateway_is_a_candidate_in_the_listed_order(module):
    assert module._open_route().candidates == LISTED


def test_a_backup_of_the_other_protocol_uses_its_own_tiers(monkeypatch):
    def tiers(provider, name):
        return {"standard": llm_config.TierModel(f"{provider}-{name}", "most tasks")}

    monkeypatch.setattr(llm_config, "tiers", tiers)
    assert anthropic_provider._model_for_route(NS(current="gpt"), "anthropic-omniroute") == "openai-gpt"


def test_a_turn_moves_to_the_other_protocol_after_its_tools_ran(monkeypatch):
    tool = NS(type="tool_use", name="lookup", input={}, id="t1")
    first = NS(content=[tool], stop_reason="tool_use", usage=_usage())
    omniroute = NS(messages=NS(stream=Mock(side_effect=[_stream_cm([], first), gateway_error(500)])))
    gpt = NS(messages=NS(stream=Mock(side_effect=[_stream_cm(["done"])])))
    monkeypatch.setattr(anthropic_provider, "list_tools", lambda *args: [])
    monkeypatch.setattr(anthropic_provider.agent_routing, "roster_for", AsyncMock(return_value=[]))
    monkeypatch.setattr(anthropic_provider, "_get_client", lambda gateway=None: gpt if gateway == "gpt" else omniroute)
    dispatch = Mock(return_value="saved result")
    monkeypatch.setattr(anthropic_provider, "_dispatch", dispatch)

    result = asyncio.run(anthropic_provider.run_chat("hello", []))

    assert (result.response, result.gateway) == ("done", "gpt")
    assert dispatch.call_count == 1  # the finished tool call is not run again
    assert gpt.messages.stream.call_args.kwargs["messages"][-1]["content"][0]["content"] == "saved result"


def test_a_confidential_completion_uses_a_trusted_gateway_of_the_other_protocol(monkeypatch):
    monkeypatch.setattr(confidentiality, "_confidential", NS(get=lambda: True))
    monkeypatch.setattr(confidentiality.gateway_client, "is_trusted", lambda name: name == "gpt")
    reply = NS(content=[NS(type="text", text="plan")], usage=_usage())
    gpt = NS(messages=NS(create=Mock(return_value=reply)))
    monkeypatch.setattr(anthropic_provider, "_get_sync_client", lambda gateway=None: gpt if gateway == "gpt" else None)

    result = anthropic_provider.run_interpret("a secret plan")

    assert (result.response, result.gateway) == ("plan", "gpt")
