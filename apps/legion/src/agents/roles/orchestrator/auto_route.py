"""What a direct hand-off to a specialist needs: who may receive it, what the user wrote and what is passed on.

The Router picks the specialist (roles/router/router_routing.py); the review check shares these helpers.
A specialist never sees the chat. A request about the user's memory, notes or lists is never handed off,
because those tools belong to the entry agent.
"""

from __future__ import annotations

import re
from typing import Any

from src.agents import agent_routing
from src.agents.agent_spec import RosterEntry

# What a specialist gets of the assistant's last message, since it never sees the chat.
_HANDOFF_CONTEXT_CHARS = 600
_OWN_MEMORY = re.compile(r"\b(?:my (?:memory|notes?|lists?)|remember (?:this|that))\b", re.IGNORECASE)
_ATTACHMENT = re.compile(r"\[\[ATTACHMENT\b[^\]]*\]\].*?\[\[/ATTACHMENT\]\]", re.DOTALL)


def routable(roster: list[RosterEntry]) -> list[RosterEntry]:
    """The specialists a question may be sent to: those with tools of their own."""
    return [entry for entry in roster if agent_routing.own_tools(entry)]


def _last_assistant(history: list[dict[str, Any]]) -> str:
    for message in reversed(history):
        if isinstance(message, dict) and message.get("role") == "assistant" and isinstance(message.get("content"), str):
            return message["content"].strip()
    return ""


def without_attachments(text: str) -> str:
    """`text` as the user wrote it: what their files say is not what they asked for."""
    return _ATTACHMENT.sub("", text)


def asks_for_own_memory(question: str) -> bool:
    """Whether the user's own words are about their memory, notes or lists."""
    return bool(_OWN_MEMORY.search(without_attachments(question)))


def _handoff(question: str, history: list[dict[str, Any]]) -> str:
    previous = _last_assistant(history)
    if not previous:
        return question
    return f"Context, the assistant's previous message: {previous[-_HANDOFF_CONTEXT_CHARS:]}\n\nUser message: {question}"
