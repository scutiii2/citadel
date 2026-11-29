"""An agent's gateways in order, and the protocol each one speaks.

An agent's list is its primary gateway, then `llm.fallback_gateways`. The list may mix protocols (anthropic and
openai): Legion's gateway layer carries a request to any of them, so the agent's provider module runs the whole list.
A gateway's protocol, which picks its model tiers and limits, is the `provider` of its saved entry, else the provider
folder of its template file; a name found nowhere is taken to speak the agent's own protocol.
"""

from __future__ import annotations

import os

from src.agents import agent_spec
from src.providers import llm_config

CHAT_PROTOCOLS = ("anthropic", "openai")


def protocol_of(name: str, own: str) -> str:
    """The protocol of gateway `name`; `own` (the agent's protocol) when it is saved nowhere or is ambiguous."""
    from src import gateway

    try:
        saved = gateway.chat_store().all().get(name)
    except Exception:  # Legion starts before gateways exist; the template files still answer
        saved = None
    if isinstance(saved, dict) and saved.get("provider") in CHAT_PROTOCOLS:
        return saved["provider"]
    try:
        blocks = llm_config.load_gateways()
    except (OSError, ValueError):
        return own
    if name in (blocks.get(own) or {}):
        return own
    return next((provider for provider in CHAT_PROTOCOLS if name in (blocks.get(provider) or {})), own)


def names() -> tuple[str, ...]:
    """This agent's gateways in the order they are tried, the primary first."""
    spec = agent_spec.current()
    primary = os.getenv("AI_AGENT_GATEWAY") or agent_spec.default_gateway(spec.llm.provider)
    return tuple(dict.fromkeys([primary, *(choice.gateway for choice in spec.llm.fallback_gateways)]))
