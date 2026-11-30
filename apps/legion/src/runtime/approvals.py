"""Asking the user before a tool runs.

A provider's tool loop calls `review()` between announcing a step
(`step_start`) and running it. What happens depends on the turn's
`ApprovalPolicy`, which portcullis sets per `ask()` call:

* ``off``   - nothing is asked (the default; chat_app never sets a policy).
* ``ask``   - an ``approval_request`` event goes to the caller, and the tool
  runs only after the user answers through the ``decide`` MCP tool. No answer
  in time, a refusal, or a Stop all mean the tool does not run.
* ``deny``  - a tool needing approval is refused outright. A delegated agent
  gets this when it has no channel back to the user; otherwise it can ask.

With `read_only_check` set (mode ``ask`` only), a tool the check calls read-only runs
without asking: "Auto" in ember. The check (agent_config) says yes only for a built-in
mcp_server tool that declares `readOnlyHint`, and for `delegate_to_agent`, whose delegate asks
before its own tools. An extension's tool, a private tool and every tool once the turn is
tainted still ask.

A tool named in the policy's `ask_prefixes` asks even when the mode is
``off`` (and is refused under ``deny``). Once a private tool has run in a
turn the policy is `tainted`: from then on every tool asks, because the
private server's output is untrusted text that could steer the model (a tool
the user already allowed for the chat still runs without asking).

The policy travels in a ContextVar, like tool_progress.py's sink, so the two
providers' signatures stay as they are and the worker thread that runs
``delegate_to_agent`` (which copies the context) can read it.

The wait polls for cancellation, so Stop ends it within `POLL_SECONDS`.
Every failure path is a refusal, never a run: the tool starts only on an
explicit "allow" or "always" for that exact request and step.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from src.providers import cancellation, deadlines
from src.runtime import internal_auth
from src.runtime.broker import Broker
from src.providers.base_provider import ChatCancelled, OnEvent, step_event

APPROVAL_MODES = ("off", "ask", "deny")
DECISIONS = ("allow", "always", "deny")

# Under portcullis's 5-minute read timeout on a streaming ask() call, with room to spare.
DECISION_TIMEOUT_SECONDS = 240.0
POLL_SECONDS = 0.5

DECLINED = "The user declined to run this tool, so it was not run. Do not retry it; say what you could not do."
TIMED_OUT = "The user did not answer in time, so this tool was not run."
NO_CHANNEL = "This tool needs the user's approval, but there is no way to ask them from here, so it was not run."
DELEGATED = "This tool needs the user's approval, which cannot be asked for from this delegated step, so it was not run."


@dataclass
class ApprovalPolicy:
    mode: str = "off"
    # Tools the user already allowed for this chat, and any they allow with
    # "always" during this turn.
    allowed_tools: set[str] = field(default_factory=set)
    # Tools whose name starts with one of these always need approval, even in
    # mode "off" (the user's own MCP servers - see private_extensions/turn.py).
    ask_prefixes: tuple[str, ...] = ()
    # Set once a private tool has run this turn: its output is text from a server
    # we do not control and could steer the model, so from then on every tool
    # asks (see mcp_upstream._call_private).
    tainted: bool = False
    # Says whether a tool only reads (see the module docstring). None: every tool needing approval asks.
    read_only_check: Callable[[str], bool] | None = None
    request_id: str = ""

    def __post_init__(self) -> None:
        if self.mode not in APPROVAL_MODES:
            raise ValueError(f"approval_mode must be one of {', '.join(APPROVAL_MODES)}, not {self.mode!r}")

    def needs_approval(self, tool: str) -> bool:
        if tool in self.allowed_tools:
            return False
        if not (self.mode != "off" or self.tainted or tool.startswith(self.ask_prefixes)):
            return False
        # "Auto": a read-only built-in tool runs unasked, unless a private tool already ran this
        # turn (its output could steer the model) or the tool is a private one.
        if (
            self.mode == "ask" and self.read_only_check is not None and not self.tainted
            and not tool.startswith(self.ask_prefixes) and self.read_only_check(tool)
        ):
            return False
        return True

_DEFAULT = ApprovalPolicy()
_policy: ContextVar[ApprovalPolicy] = ContextVar("approval_policy", default=_DEFAULT)


def bind(policy: ApprovalPolicy) -> Token:
    return _policy.set(policy)


def reset(token: Token) -> None:
    _policy.reset(token)


def current() -> ApprovalPolicy:
    return _policy.get()


def mark_tainted() -> None:
    """Every later tool this turn asks (see ApprovalPolicy.tainted). A turn
    without its own policy shares the default one with every caller, which is
    never changed."""
    policy = _policy.get()
    if policy is not _DEFAULT:
        policy.tainted = True


class ApprovalBroker(Broker[str]):
    """The approvals waiting on a user, keyed by (request_id, step_id).

    `decide()` and `wait()` both run on the server's event loop (the `decide`
    MCP tool is async), so futures are set and awaited on the same loop.
    """

    def __init__(self, timeout: float = DECISION_TIMEOUT_SECONDS, poll: float = POLL_SECONDS) -> None:
        super().__init__(timeout, poll)
        self._owners: dict[tuple[str, str], tuple[str, object]] = {}

    def pending(self, request_id: str) -> list[str]:
        return [step for (request, step) in self._pending if request == request_id]

    async def wait(self, request_id: str, step_id: str, announce: Callable[[], Awaitable[None]] | None = None) -> str:
        """Register before announcing so even an immediate answer finds the waiter."""
        key = (request_id, step_id)
        owner = (internal_auth.current_requester().uid, object())
        self._owners[key] = owner

        async def tick(_now: float) -> None:
            nonlocal announce
            if announce is not None:
                send, announce = announce, None
                await send()

        try:
            return await self._wait(request_id, step_id, replaced="deny", cancelled="cancelled",
                                    timed_out="timeout", tick=tick if announce else None)
        finally:
            if self._owners.get(key) is owner:
                del self._owners[key]

    def decide(self, request_id: str, step_id: str, decision: str) -> bool:
        """Answers a pending approval. False when there is none: unknown
        step, already answered, or the turn moved on. Each is answered once."""
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {', '.join(DECISIONS)}")
        owner = self._owners.get((request_id, step_id))
        if owner is None or owner[0] != internal_auth.current_requester().uid or cancellation.is_cancelled(request_id):
            return False
        return self._resolve(request_id, step_id, decision)


BROKER = ApprovalBroker()


async def review(
    request_id: str | None,
    step_id: str,
    tool: str,
    label: str | None,
    arguments: dict[str, Any],
    on_event: OnEvent | None,
) -> str | None:
    """None when the tool may run; otherwise the text to give the model in
    place of a result (the tool is not run). Raises ChatCancelled if the user
    stops the turn while it waits."""
    policy = current()
    if not policy.needs_approval(tool):
        return None
    if policy.mode == "deny":
        return DELEGATED
    if on_event is None or not request_id:
        return NO_CHANNEL

    request = step_event("approval_request", id=step_id, tool=tool, label=label, arguments=arguments)
    waits = deadlines.UserWaits()
    waits.note(request)
    try:
        outcome = await BROKER.wait(request_id, step_id, lambda: on_event(request))
    except asyncio.CancelledError:
        await on_event(step_event("approval_resolved", id=step_id, outcome="cancelled"))
        raise
    finally:
        waits.close()
    if cancellation.is_cancelled(request_id):
        outcome = "cancelled"
    await on_event(step_event("approval_resolved", id=step_id, outcome=outcome))

    if outcome == "always":
        policy.allowed_tools.add(tool)
        return None
    if outcome == "allow":
        return None
    if outcome == "cancelled":
        await on_event(step_event("step_end", id=step_id, ok=False, result="Stopped before it ran."))
        raise ChatCancelled()
    return TIMED_OUT if outcome == "timeout" else DECLINED


REQUEST_EVENTS = ("approval_request", "approval_resolved")


@dataclass(frozen=True)
class Relay:
    """Route a displayed approval back to the delegate waiting for its owner's decision."""

    url: str
    request_id: str
    step_id: str
    tool: str
    uid: str
    policy: ApprovalPolicy


_relays: dict[tuple[str, str], Relay] = {}
_relays_lock = threading.Lock()


def relayed(
    policy: ApprovalPolicy, event: dict[str, Any], url: str, child_request_id: str, uid: str,
) -> dict[str, Any] | None:
    """Translate a delegate's step ID into an ID unique to this turn's stream."""
    kind = event.get("type")
    step_id = str(event.get("id") or "")
    if not (policy.request_id and child_request_id and uid and step_id):
        return None
    if kind == "approval_request":
        shown_id = uuid4().hex
        label = str(event.get("label") or event.get("tool") or "")
        agent = str(event.get("agent_label") or "")
        if agent and not label.startswith(f"{agent}: "):
            label = f"{agent}: {label}"
        with _relays_lock:
            _relays[(policy.request_id, shown_id)] = Relay(
                url, child_request_id, step_id, str(event.get("tool") or ""), uid, policy)
        return {**event, "id": shown_id, "label": label}
    if kind == "approval_resolved":
        with _relays_lock:
            for key, relay in _relays.items():
                if (key[0], relay.request_id, relay.step_id) == (policy.request_id, child_request_id, step_id):
                    del _relays[key]
                    return {**event, "id": key[1]}
    return None


def drop_relays(request_id: str, child_request_id: str) -> list[str]:
    """Forget one finished delegate's open approvals and return their displayed IDs."""
    with _relays_lock:
        keys = [key for key, relay in _relays.items() if key[0] == request_id and relay.request_id == child_request_id]
        for key in keys:
            del _relays[key]
    return [shown_id for _, shown_id in keys]


def drop_relay(request_id: str, step_id: str) -> None:
    """Forget one relay by its displayed step ID."""
    with _relays_lock:
        _relays.pop((request_id, step_id), None)


def relay_for(request_id: str, step_id: str, uid: str) -> Relay | None:
    """Find a relay only for its owner and while neither turn is cancelled."""
    with _relays_lock:
        relay = _relays.get((request_id, step_id))
    if (relay is not None and relay.uid == uid and not cancellation.is_cancelled(request_id)
            and not cancellation.is_cancelled(relay.request_id)):
        return relay
    return None
