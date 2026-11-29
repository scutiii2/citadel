"""The auto route settings, and the turn that a hand-off to a specialist replaces."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from src.agents import agent_config, agent_spec
from src.agents.agent_spec import AgentSpec, LlmSpec
from src.providers.decision import settings
from src.providers.base_provider import ChatResult


@pytest.fixture(autouse=True)
def fresh_settings():
    settings.reset_cache()
    yield
    settings.reset_cache()


# --- the settings ---------------------------------------------------------------------------

def use_section(monkeypatch, section):
    monkeypatch.setattr(settings, "read_section", lambda path, name, default=None: section)


def test_auto_route_is_off_by_default(monkeypatch):
    use_section(monkeypatch, {})
    assert settings.settings().auto_route == settings.AutoRouteSettings(enabled=False, min_confidence=60)


def test_auto_route_settings_are_read(monkeypatch):
    use_section(monkeypatch, {"auto_route": {"enabled": True, "min_confidence": 70}})
    assert settings.settings().auto_route == settings.AutoRouteSettings(enabled=True, min_confidence=70)


@pytest.mark.parametrize("auto", [[], {"nope": 1}, {"enabled": 1}, {"min_confidence": 101}, {"min_confidence": True}])
def test_a_bad_auto_route_section_is_refused(monkeypatch, auto):
    use_section(monkeypatch, {"auto_route": auto})
    with pytest.raises(ValueError, match="auto_route"):
        settings.settings()


# --- the turn in agent_config ---------------------------------------------------------------

def run_chat(monkeypatch, routed):
    spec = AgentSpec(id="calc", label="Calc", port=9103, llm=LlmSpec(provider="anthropic"))
    monkeypatch.setattr(agent_spec, "_current", spec)
    provider = AsyncMock(return_value=ChatResult(response="from the model"))
    monkeypatch.setattr(agent_config._PROVIDER_MODULE, "run_chat", provider)
    monkeypatch.setattr(agent_config.router_routing, "route_turn", AsyncMock(return_value=(routed, None, "")))
    return asyncio.run(agent_config.run_chat("q", [])), provider


def test_a_routed_turn_never_runs_the_agents_own_model(monkeypatch):
    routed = ChatResult(response="from the specialist", model_note="routed straight to Researcher (researcher, 90%)")

    result, provider = run_chat(monkeypatch, routed)

    assert result is routed and result.response == "from the specialist" and not provider.called
    assert result.delegated_usage == []


def test_no_route_runs_the_agent_as_usual(monkeypatch):
    result, provider = run_chat(monkeypatch, None)

    assert result.response == "from the model" and provider.called
