"""Shared types for ai_agent's LLM providers.

Trimmed from chat_app/src/services/llm/base.py: this project pins one
provider+model per instance (see agent_config.py) rather than routing
between several, so ProviderSpec/ModelOption/ModelAvailability* and the
Ollama-only RecursiveRoundRecord - all built for chat_app's per-request
provider dropdown - have no equivalent need here. ChatCancelled,
ToolCallRecord and ChatResult carry over. SYSTEM_PROMPT moved to
agent_roles.py, which composes it from the agent file
instead of a fixed string.
"""

from __future__ import annotations

import asyncio
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import anyio.to_thread

from src.agents import agent_events

from src.tools.mcp_client import tool_progress
from src.providers import cancellation, cooldown, deadlines
from src.runtime import elicitations


OnEvent = Callable[[dict[str, Any]], Awaitable[None]]
"""Async callback a streaming-capable provider's run_chat calls once per
step_start/step_end/token event, in order, from inside its own
tool-calling loop. None when the caller (agent_config.run_chat) doesn't
want live events - every call site must no-op cleanly when this is None,
never assume it's set."""


def step_event(kind: str, **fields: Any) -> dict[str, Any]:
    """Stamps a `type` key onto an event dict - the one place that shape
    is defined, so server.py's ctx.report_progress(message=json.dumps(...))
    and chat_app's SSE frames agree on field names without repeating the
    literal "type" key at every call site."""
    return {"type": kind, **fields}


async def dispatch_with_progress(
    dispatch: Callable[..., str], on_event: OnEvent | None, step_id: str, *args: Any
) -> str:
    """Runs a provider's blocking tool ``dispatch`` on a worker thread and,
    while it runs, turns every progress message the tool reports into a
    ``step_progress`` event for that step (see tool_progress.py). It also
    carries ``agent_events`` emitted by a delegated call. With
    ``on_event`` None it is a plain worker-thread call."""
    if on_event is None:
        return await anyio.to_thread.run_sync(dispatch, *args)
    loop = asyncio.get_running_loop()
    pending: list[Any] = []
    pending_lock = threading.Lock()
    closed = False
    # Import locally because approvals imports this module.
    from src.runtime import approvals

    request_id = approvals.current().request_id
    open_approvals: set[str] = set()
    # Pause time limits while a question or approval is open.
    waits = deadlines.UserWaits()

    async def deliver(event: dict[str, Any]) -> None:
        waits.note(event)
        if event["type"] == "approval_request":
            open_approvals.add(event["id"])
        elif event["type"] == "approval_resolved":
            open_approvals.discard(event["id"])
        await on_event(event)

    def sink(message: str) -> None:
        event_sink(step_event("step_progress", id=step_id, message=message))

    def event_sink(event: dict[str, Any]) -> None:
        with pending_lock:
            if not closed:
                pending.append(asyncio.run_coroutine_threadsafe(deliver(event), loop))

    token = tool_progress.bind(sink)
    events_token = agent_events.bind(event_sink, step_id)
    channel_token = elicitations.bind_channel(deliver, loop)
    try:
        # shortcut: a waiting question holds one worker thread (anyio allows 40); raise the limiter if many users wait at once
        return await anyio.to_thread.run_sync(dispatch, *args)
    finally:
        # A deadline may leave a worker finishing cooperatively; its late events
        # must not reopen a finished turn or target a closed event loop.
        with pending_lock:
            closed = True
        elicitations.reset_channel(channel_token)
        agent_events.reset(events_token)
        tool_progress.reset(token)
        # Deliver every queued progress event before the caller's step_end.
        try:
            await asyncio.gather(*(asyncio.wrap_future(f) for f in pending), return_exceptions=True)
        finally:
            waits.close()
            # Close leftover cards because the bridge can no longer relay their resolutions.
            for approval_id in open_approvals:
                approvals.drop_relay(request_id, approval_id)
                await on_event(step_event("approval_resolved", id=approval_id, outcome="cancelled"))


class LiveUsage:
    """Emits running "usage" events so the chat can show tokens while a
    reply is still being written, not only once it completes.

    Providers only report exact usage when a round ends, so mid-round the
    figure is an estimate: the exact total of finished rounds plus about one
    token per 4 streamed characters (`estimated: True`). When a round ends
    `round_done` replaces the estimate with the exact total
    (`estimated: False`). Estimates are throttled to one event per
    `min_interval` seconds - a token event per chunk is already plenty of
    traffic. `on_event` may be None (non-streaming callers): then no-op.
    """

    def __init__(self, on_event: Callable[[dict[str, Any]], Awaitable[None]] | None, min_interval: float = 0.4) -> None:
        self._on_event = on_event
        self._min_interval = min_interval
        self._exact = 0
        self._chars = 0
        self._last = 0.0

    async def chars(self, count: int) -> None:
        self._chars += count
        now = time.monotonic()
        if self._on_event is None or now - self._last < self._min_interval:
            return
        self._last = now
        await self._on_event(step_event("usage", total_tokens=self._exact + self._chars // 4, estimated=True))

    async def round_done(self, round_tokens: int | None) -> None:
        self._chars = 0
        if round_tokens is not None:
            self._exact += round_tokens
        if self._on_event is not None:
            await self._on_event(step_event("usage", total_tokens=self._exact, estimated=False))


class ChatCancelled(Exception):
    """Raised by a provider the moment it notices (via cancellation.py,
    checked between rounds of its tool-calling loop) that the user
    cancelled this turn. Caught in server.py's ask() tool, which turns it
    into a clean {"cancelled": True} result rather than an MCP tool
    error - this is an expected user action, not a failure."""


@asynccontextmanager
async def cancel_on_stop(request_id: str | None):
    """Turns a user Stop into ChatCancelled even while the body awaits a slow
    model stream, which the between-rounds checks alone cannot interrupt."""
    task = asyncio.current_task()
    fired = False

    async def watch() -> None:
        nonlocal fired
        while not cancellation.is_cancelled(request_id):
            await asyncio.sleep(0.1)
        fired = True
        task.cancel()

    watcher = asyncio.create_task(watch())
    try:
        yield
    except asyncio.CancelledError:
        if not fired:
            raise
        task.uncancel()
        raise ChatCancelled() from None
    finally:
        watcher.cancel()


@dataclass
class ToolCallRecord:
    """One tool invocation's full detail - name, the arguments the model
    supplied, the result text that went back to it, and its outcome if known."""

    name: str
    arguments: dict[str, Any]
    result: str
    ok: bool | None = None


@dataclass
class ChatResult:
    response: str
    tools_used: list[str] = field(default_factory=list)
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    provider_id: str = ""
    model: str = ""
    gateway: str | None = None
    gateway_switches: list[dict[str, str]] = field(default_factory=list)
    total_tokens: int | None = None
    context_tokens: int | None = None
    # What fills context_tokens, as [{"id", "label", "tokens"}] (see
    # llm/context_breakdown.py); empty when the provider reported no size.
    context_breakdown: list[dict[str, Any]] = field(default_factory=list)
    # True when the parts were counted by the provider, not estimated.
    context_breakdown_exact: bool = False
    # Sums across every round of the turn, like total_tokens.
    input_tokens: int | None = None
    output_tokens: int | None = None
    # The part of input_tokens the provider served from its prompt cache.
    cached_input_tokens: int = 0
    # Usage of every agent this turn delegated to; own usage is not repeated here.
    delegated_usage: list[dict[str, Any]] = field(default_factory=list)
    delegated_tool_calls: list[dict[str, Any]] = field(default_factory=list)
    # The strength tier this turn ran on when the caller asked for one, and a
    # note when the request was changed (see llm/model_tiers.py).
    model_tier: str | None = None
    model_note: str = ""
    # The reasoning effort a caller asked for and this turn ran at, and a note
    # when the request was capped (see llm/reasoning_effort.py).
    reasoning_effort: str | None = None
    effort_note: str = ""
    # Private extensions that could not be used this turn (see private_extensions/turn.py):
    # [{"id", "label", "error"}]. The turn went on without their tools.
    private_extension_errors: list[dict[str, str]] = field(default_factory=list)
    # False for an entry turn answered entirely by a delegated specialist.
    model_executed: bool = True
    status: str | None = None
    no_answer: bool = False
    units: list[dict[str, Any]] = field(default_factory=list)


class BaseProvider:
    """Shared, provider-agnostic pieces of claude_provider.py and
    openai_provider.py: key/cooldown checks, the delegate-or-call_tool
    dispatch, and default-model resolution from gateways/<provider>/<gateway>.json's
    gateway block (so an OpenRouter-style gateway model override works the
    same way for both).

    The SDK-shaped bits (client construction, the tool-calling loop
    itself) stay in each subclass since the Anthropic Messages API and
    OpenAI Responses API are structurally different - forcing those into
    a shared method would just replace duplication with a pile of hooks.
    """

    PROVIDER_ID: str
    DEFAULT_MODEL_FALLBACK: str

    @classmethod
    def has_api_key(cls) -> bool:
        """Whether the CURRENTLY SELECTED gateway (the agent's primary) has its
        required secret(s) resolved - gateway-specific, since each block in
        gateways/<provider>/<gateway>.json points at different env var(s). Each
        subclass overrides this to check its own gateway's shape (plain
        api_key/auth_token vs bedrock's AWS triple vs vertex's project_id).
        """
        raise NotImplementedError

    @classmethod
    def is_available(cls) -> bool:
        return cls.has_api_key() and not cooldown.is_in_cooldown(cls.PROVIDER_ID)

    @classmethod
    def resolve_default_model(cls) -> str:
        return cls.DEFAULT_MODEL_FALLBACK
