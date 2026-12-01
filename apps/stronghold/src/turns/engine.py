"""Server-run chat turns (moved here from Portcullis in Plan 10).

Stronghold asks the agent itself, saves the answer and records the tokens,
so a turn finishes even if the browser closes. Browsers only watch: any
number of them can subscribe to a turn's live events, leave, and come back.

Replay stays small however long the answer is: streamed text is kept as one
growing string, and a subscriber that joins late (or fell behind the event
buffer) first gets a "snapshot" of the text so far, then live events.

Turns survive browser disconnects, not a Stronghold restart (state is in memory, so run ONE replica): on shutdown a
running turn saves what it has, marked as interrupted.
"""

from __future__ import annotations

import asyncio
import json
import logging
import traceback
import uuid
from collections import deque
from collections.abc import AsyncIterator, Coroutine
from dataclasses import dataclass, field, replace
from itertools import count
from time import monotonic
from typing import Any

from src.agents.directory import AgentDirectory, AgentEntry
from src.agents.gateway import AgentCallError, AgentGateway, Caller
from src.brain.compaction import CompactionError, StackCompactor
from src.chats.store import ChatNotFound, ChatStore, message_time
from src.triage.questions import TriageQuestions, TriageRejected, TriageUnavailable
from src.turns import elicitation_events, question_answers, summarization
from src.turns.logs import TurnLogs
from src.turns.step_digest import is_private_memory_tool
from src.usage.rows import stored_rows, usage_rows
from src.usage.service import UsageService
from src.usage.settings import Pricing, UsageSettings, with_cost
from src.citadel_auth import current_requester_token, requester_token_provider
from src.turns.requester_tokens import RequesterRenewal, RequesterRefreshError

logger = logging.getLogger(__name__)

TERMINAL = ("final", "error")
# Events a subscriber can't rebuild from the snapshot are kept; tokens are
# folded into Turn.text instead, so this bounds memory, not answer length.
EVENT_BUFFER = 256
HEARTBEAT_SECONDS = 15.0
# How long a stopped answer is still awaited in the background, to record its usage.
STOP_GRACE_SECONDS = 120.0
# How much of an answer the chat-turn log keeps.
TRACE_RESPONSE_MAX = 4000
# How much of each tool step's result is saved on the answer (chat_app's
# _STEP_RESULT_MAX), and how many steps at most.
STEP_RESULT_MAX = 4000
MAX_STEPS = 50
# StepIn.agent_label's limit.
AGENT_LABEL_MAX = 120
# Most agents one answer's usage is split into (its own plus delegated ones).
MAX_AGENT_USAGE_ROWS = 20
# Most parts, and the longest id and label, of an answer's context breakdown
# (ContextPartIn's limits).
MAX_CONTEXT_PARTS = 12
CONTEXT_PART_ID_MAX = 40
CONTEXT_PART_LABEL_MAX = 60
# Caps on what a delegated agent's live events may carry to a browser.
AGENT_QUESTION_MAX = 500
AGENT_TEXT_MAX = 4000
# How much of one agent's prompt the chat-turn log keeps (newest messages first),
# and how many tool names it lists per agent.
TRACE_PROMPT_MAX = 12_000
TRACE_TOOLS_MAX = 10


class TurnConflict(Exception):
    """This chat already has a turn running."""


class TooManyTurns(Exception):
    """This account already runs the maximum number of turns."""


class TurnNotFound(Exception):
    """No turn for this chat (never started, or its replay expired)."""


@dataclass(frozen=True)
class TurnOptions:
    """What the browser chose for this question."""

    caveman: bool = False
    # The agent gets no earlier messages (and nothing is summarized for it).
    independent: bool = False
    # Task checklist toggles: the agent may use update_plan, and updates it only on a status change.
    plan: bool = True
    plan_lean: bool = True
    # Count the context window's parts with the provider's token counter (ai_agent falls back to an estimate).
    exact_context: bool = False
    # Ask the user before each tool runs, except the tools they already
    # allowed for this chat.
    ask_before_tools: bool = False
    allowed_tools: tuple[str, ...] = ()
    # With ask_before_tools: built-in tools that only read run without asking ("Auto").
    allow_read_only: bool = False
    # Tools the account switched off for its own chats; the agent neither offers nor runs them.
    disabled_tools: tuple[str, ...] = ()
    # Account caps only lower the configured response limits.
    limits: dict[str, int] = field(default_factory=dict)
    # The browser can show the agent's clickable questions and send answers back.
    can_ask: bool = False
    # The browser can show an outside server's own questions and send answers back.
    can_elicit: bool = False
    # The account's enabled private extensions as ai_agent wants them ({id, label, url, headers});
    # headers are secrets, so this never shows in repr(). Loaded server-side, never from the browser.
    private_extensions: tuple[dict[str, Any], ...] = field(default=(), repr=False)
    # Enabled ones left out because their headers cannot be read: {id, label, error}.
    private_skipped: tuple[dict[str, str], ...] = ()
    # Other things to tell the user before the answer: {id, label, error, message}.
    notices: tuple[dict[str, str], ...] = ()


def _iso(value: Any) -> str | None:
    """A naive-UTC datetime as the ISO string with "Z" ai_agent sent it as."""
    return value.isoformat(timespec="milliseconds") + "Z" if hasattr(value, "isoformat") else None


def _agent_usage(row: dict[str, Any]) -> dict[str, Any]:
    """One saved `agent_usage` entry from a usage row: who, which model, where
    it ran and when, and the token counts that are known."""
    entry = {
        "agent": row["agent"] or "unknown",
        "agent_label": row.get("agent_label"),
        "provider_id": row.get("provider_id"),
        "gateway": row.get("gateway"),
        "model": row["model"],
        "input_tokens": row["input_tokens"],
        "output_tokens": row["output_tokens"],
        "total_tokens": row["total_tokens"],
        "context_tokens": row.get("context_tokens"),
        "context_window": row.get("context_window"),
        "started_at": _iso(row.get("started_at")),
        "finished_at": _iso(row.get("finished_at")),
        **_context_breakdown(row),
    }
    if entry.get("context_breakdown") and row.get("context_breakdown_exact") is False:
        entry["context_breakdown_exact"] = False
    return {key: value for key, value in entry.items() if value is not None}


def _usage_fields(result: dict[str, Any]) -> dict[str, Any]:
    """Who used the tokens and the whole answer's total, when the answer's own figures do
    not say it: several agents ran, or the answering agent's own model never did
    (the router sent the question straight to a specialist)."""
    rows = usage_rows(result)
    if not rows or (len(rows) == 1 and result.get("total_tokens")):
        return {}
    # Router voter rows can be many: past the limit they are the ones to drop.
    shown = rows if len(rows) <= MAX_AGENT_USAGE_ROWS else sorted(rows, key=lambda row: row["agent"] == "router")
    return {
        "turn_tokens": sum(row["total_tokens"] for row in rows),
        "agent_usage": [_agent_usage(row) for row in shown[:MAX_AGENT_USAGE_ROWS]],
    }


def _context_breakdown(result: dict[str, Any]) -> dict[str, Any]:
    """The answer's `context_breakdown` as {"context_breakdown": [...]} - or
    nothing when ai_agent sent none or an entry is malformed, plus
    `context_breakdown_exact` when ai_agent counted with the provider. Only what the
    route's ContextPartIn accepts is kept, so the saved answer can always be
    sent back by the browser."""
    raw = result.get("context_breakdown")
    if not isinstance(raw, list):
        return {}
    parts: list[dict[str, Any]] = []
    for part in raw[:MAX_CONTEXT_PARTS]:
        if not isinstance(part, dict):
            return {}
        part_id, label, tokens = part.get("id"), part.get("label"), part.get("tokens")
        if not isinstance(part_id, str) or not isinstance(label, str):
            return {}
        if not isinstance(tokens, int) or isinstance(tokens, bool) or tokens < 0:
            return {}
        parts.append({"id": part_id[:CONTEXT_PART_ID_MAX], "label": label[:CONTEXT_PART_LABEL_MAX], "tokens": tokens})
    if not parts:
        return {}
    return {
        "context_breakdown": parts[:MAX_CONTEXT_PARTS],
        **({"context_breakdown_exact": True} if result.get("context_breakdown_exact") is True else {}),
    }


@dataclass(eq=False)
class Turn:
    owner: str
    chat_id: str
    agent: AgentEntry
    caller: Caller
    options: TurnOptions = field(default_factory=TurnOptions)
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    question: str = ""
    started_at: float = field(default_factory=monotonic)
    status: str = "running"  # running | completed | failed | cancelled
    text: str = ""  # answer streamed so far
    activity: str = ""  # current tool step label, if any
    # Tool steps so far: {id, tool, label, arguments, ok, result}; saved on the
    # answer so a reload can still show "Ran N tools".
    steps: list[dict[str, Any]] = field(default_factory=list)
    # (agent id, step id) -> index in `steps`: a specialist's step ids can
    # equal the orchestrator's own.
    step_index: dict[tuple[str, str], int] = field(default_factory=dict)
    # Agents working right now, outermost first: {agent_id, label, since, step_id}.
    active_agents: list[dict[str, str]] = field(default_factory=list)
    # Tool runs waiting for the user's answer, by step id: {id, tool, label, arguments}.
    pending_approvals: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Questions waiting for the user's answer, by step id: {id, questions}.
    pending_questions: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Outside servers' questions waiting for the user, by elicitation id.
    pending_elicitations: dict[str, dict[str, Any]] = field(default_factory=dict)
    plans: dict[str, dict[str, Any]] = field(default_factory=dict)
    # What the chat-turn log says about each agent that ran, and the prompts it got (same order).
    trace_agents: list[dict[str, Any]] = field(default_factory=list)
    trace_prompts: list[dict[str, Any]] = field(default_factory=list)
    # Reuse the persisted stack privacy flag for long-term memory calls as well.
    stack_tool_used: bool = False
    sequence: int = 0
    events: deque = field(default_factory=lambda: deque(maxlen=EVENT_BUFFER))
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    cancel_requested: bool = False
    asking: bool = False
    stop_overdue: asyncio.Event = field(default_factory=asyncio.Event)
    finishing: bool = False  # the answer is being saved: only one ending per turn
    task: asyncio.Task | None = None
    finished_at: float | None = None
    requester_token: str = field(default="", repr=False)

    def snapshot(self) -> dict[str, Any]:
        return {
            "type": "snapshot",
            "text": self.text,
            "activity": self.activity,
            "steps": [dict(s) for s in self.steps],
            "approvals": [dict(a) for a in self.pending_approvals.values()],
            "questions": [dict(q) for q in self.pending_questions.values()],
            "elicitations": [dict(e) for e in self.pending_elicitations.values()],
            "plans": [dict(p) for p in self.plans.values()],
            "active_agents": [dict(a) for a in self.active_agents],
            "sequence": self.sequence,
        }

    def record_approval(self, event: dict[str, Any]) -> None:
        """Remembers a tool run that waits for the user, so a browser that
        joins late (or reloads) still gets its question."""
        step_id = str(event.get("id") or "")
        if not step_id:
            return
        self.pending_approvals[step_id] = {
            "id": step_id,
            "tool": str(event.get("tool") or ""),
            "label": str(event.get("label") or ""),
            "arguments": event.get("arguments") if isinstance(event.get("arguments"), dict) else {},
        }

    def record_question(self, event: dict[str, Any]) -> None:
        """Remembers questions that wait for the user, so a browser that joins
        late (or reloads) still gets them."""
        step_id = str(event.get("id") or "")
        if not step_id:
            return
        self.pending_questions[step_id] = {"id": step_id, "questions": event.get("questions") or []}

    def record_elicitation(self, event: dict[str, Any]) -> None:
        """Remembers a server's question that waits for the user, for a browser that joins late."""
        if event.get("id"):
            self.pending_elicitations[event["id"]] = {k: v for k, v in event.items() if k != "type"}

    def record_plan(self, event: dict[str, Any]) -> None:
        """Keep each agent's latest checklist for a reconnect, only this turn."""
        agent_id = str(event.get("agent_id") or "")
        if not event.get("items"):
            self.plans.pop(agent_id, None)
        elif agent_id in self.plans or len(self.plans) < MAX_AGENT_USAGE_ROWS:
            self.plans[agent_id] = {
                "agent_id": agent_id, "agent_label": str(event.get("agent_label") or "")[:AGENT_LABEL_MAX],
                "items": event["items"],
            }

    def record_agent(self, event: dict[str, Any]) -> None:
        """Folds agent_start / agent_end into the stack of working agents."""
        agent_id = str(event.get("agent_id") or "")
        step_id = str(event.get("step_id") or "")
        if event.get("type") == "agent_start":
            self.active_agents.append(
                {
                    "agent_id": agent_id,
                    "label": str(event.get("agent_label") or ""),
                    "since": str(event.get("at") or ""),
                    "step_id": step_id,
                }
            )
        else:
            self.active_agents = [
                a for a in self.active_agents if not (a["step_id"] == step_id and a["agent_id"] == agent_id)
            ]

    def record_step(self, event: dict[str, Any]) -> None:
        """Folds a step_start / step_end event into `steps`."""
        step_id = str(event.get("id") or "")
        key = (str(event.get("agent_id") or ""), step_id)
        if event.get("type") == "step_start":
            if len(self.steps) >= MAX_STEPS:
                return
            self.step_index[key] = len(self.steps)
            step = {
                "id": step_id,
                "tool": str(event.get("tool") or ""),
                "label": str(event.get("label") or ""),
                "arguments": event.get("arguments") if isinstance(event.get("arguments"), dict) else {},
                "ok": None,
                "result": "",
            }
            if event.get("agent_id"):
                step["agent_id"] = str(event["agent_id"])
                step["agent_label"] = str(event.get("agent_label") or "")[:AGENT_LABEL_MAX]
            self.steps.append(step)
        elif key in self.step_index:
            step = self.steps[self.step_index[key]]
            step["ok"] = bool(event.get("ok"))
            step["result"] = str(event.get("result") or "")[:STEP_RESULT_MAX]


class TurnRegistry:
    """One per app; every lookup is scoped to an account."""

    def __init__(
        self,
        chats: ChatStore,
        usage_service: UsageService,
        gateway: AgentGateway,
        usage: UsageSettings,
        logs: TurnLogs,
        *,
        pricing: Pricing,
        directory: AgentDirectory | None = None,
        max_running_per_account: int = 3,
        retention_seconds: float = 120.0,
        requester_refresh=None,
        keyring=None,
        compactor: StackCompactor | None = None,
    ) -> None:
        self._chats = chats
        self._usage_service = usage_service
        self._gateway = gateway
        self._usage = usage
        self._logs = logs
        self._pricing = pricing
        self._directory = directory
        self._compactor = compactor
        self._max_running = max_running_per_account
        self._retention = retention_seconds
        self._requester_refresh, self._keyring = requester_refresh, keyring
        self._turns: dict[tuple[str, str], Turn] = {}
        self._sequences = count(1)
        self._background: set[asyncio.Task] = set()  # stopped answers and stop requests still running

    # --- queries -------------------------------------------------------------

    def get(self, owner: str, chat_id: str) -> Turn | None:
        self._expire_finished()
        return self._turns.get((owner, chat_id))

    def is_running(self, owner: str, chat_id: str) -> bool:
        turn = self.get(owner, chat_id)
        return turn is not None and turn.status == "running"

    def running_chat_ids(self, owner: int) -> set[str]:
        return {c for (a, c), t in self._turns.items() if a == owner and t.status == "running"}

    # --- control -------------------------------------------------------------

    def ensure_capacity(self, owner: str, chat_id: str) -> None:
        """Raises when a turn for this chat could not start now."""
        if self.is_running(owner, chat_id):
            raise TurnConflict(chat_id)
        if len(self.running_chat_ids(owner)) >= self._max_running:
            raise TooManyTurns(owner)

    def start(
        self, owner: str, chat_id: str, agent: AgentEntry, caller: Caller, options: TurnOptions | None = None
    ) -> Turn:
        """Starts answering the chat's last message (the caller saved the
        question first). Returns at once; the work runs as a task."""
        self.ensure_capacity(owner, chat_id)
        turn = Turn(owner=owner, chat_id=chat_id, agent=agent, caller=caller, options=options or TurnOptions(),
                    requester_token=current_requester_token() or caller.requester_token)
        self._turns[(owner, chat_id)] = turn
        turn.task = asyncio.create_task(self._run(turn), name=f"turn {chat_id}")
        return turn

    async def cancel(self, owner: str, chat_id: str) -> bool:
        """Ends the turn for the user at once, with whatever had streamed. The
        agent is told to stop in the background: it may be slow, restarted or
        frozen. Its late answer is not saved, but its usage is still recorded."""
        turn = self.get(owner, chat_id)
        if turn is None or turn.status != "running" or turn.cancel_requested:
            return False
        turn.cancel_requested = True
        self._keep(turn.task)
        if turn.asking:
            asyncio.get_running_loop().call_later(STOP_GRACE_SECONDS, turn.stop_overdue.set)
            self._keep(asyncio.create_task(self._stop_agent(turn), name=f"stop {chat_id}"))
        await self._publish(turn, {"type": "cancelling"})
        if not turn.finishing:  # else the answer arrived first and is being saved
            await self._end_stopped(turn)
        return True

    def _keep(self, task: asyncio.Task) -> None:
        """Holds a background task until it ends: its turn may be replaced by the chat's next one."""
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def _stop_agent(self, turn: Turn) -> None:
        try:
            await _unless_overdue(
                turn.stop_overdue, self._gateway.cancel(turn.agent.url, turn.caller, turn.request_id))
        except AgentCallError as error:
            logger.warning("cancel of turn %s failed: %s", turn.request_id, error)

    async def _end_stopped(self, turn: Turn) -> None:
        # Nothing may be left looking as if it still runs or waits for the user.
        for kind, pending in (("approval", turn.pending_approvals), ("question", turn.pending_questions),
                              ("elicitation", turn.pending_elicitations)):
            for item_id in list(pending):
                await self._publish(turn, {"type": f"{kind}_resolved", "id": item_id, "outcome": "cancelled"})
        for step in [step for step in turn.steps if step["ok"] is None]:
            agent = {"agent_id": step["agent_id"]} if "agent_id" in step else {}
            await self._publish(turn, {"type": "step_end", "id": step["id"], **agent, "ok": False, "result": "Stopped."})
        content = f"{turn.text}\n\n⏹️ Cancelled." if turn.text else "⏹️ Cancelled."
        message = {"role": "assistant", "content": content, "agent": turn.agent.id,
                   "duration_s": round(monotonic() - turn.started_at, 1)}
        await self._finish(turn, message, status="cancelled", error=None, cancelled=True)

    def pending_approval(self, owner: str, chat_id: str, step_id: str) -> dict[str, Any] | None:
        """The tool run of this step that is waiting for an answer, if any."""
        turn = self.get(owner, chat_id)
        if turn is None or turn.status != "running":
            return None
        return turn.pending_approvals.get(step_id)

    async def decide(self, owner: str, chat_id: str, step_id: str, decision: str) -> bool:
        """Answers a waiting tool approval of this account's running turn.
        False when that step is not waiting (unknown, already answered, or the
        turn moved on). The agent then reports the outcome as an
        `approval_resolved` event, which clears it for every watcher."""
        turn = self.get(owner, chat_id)
        if turn is None or turn.status != "running" or step_id not in turn.pending_approvals:
            return False
        return await self._gateway.decide(turn.agent.url, turn.caller, turn.request_id, step_id, decision)

    def pending_question(self, owner: str, chat_id: str, step_id: str) -> dict[str, Any] | None:
        """The question set of this step that is waiting for an answer, if any."""
        turn = self.get(owner, chat_id)
        if turn is None or turn.status != "running":
            return None
        return turn.pending_questions.get(step_id)

    async def answer(
        self, owner: str, chat_id: str, step_id: str, answers: list[dict[str, Any]], skipped: bool
    ) -> bool:
        """Sends the user's answers (or a skip) for a waiting question of this
        account's running turn. False when it is not waiting (unknown, already
        answered, or the turn moved on). The agent then reports the outcome as a
        `question_resolved` event, which clears it for every watcher."""
        turn = self.get(owner, chat_id)
        if turn is None or turn.status != "running" or step_id not in turn.pending_questions:
            return False
        return await self._gateway.answer_question(turn.agent.url, turn.caller, turn.request_id, step_id, answers, skipped)

    def pending_elicitation(self, owner: str, chat_id: str, elicitation_id: str) -> dict[str, Any] | None:
        """The server question with this id that is waiting for an answer, if any."""
        turn = self.get(owner, chat_id)
        if turn is None or turn.status != "running":
            return None
        return turn.pending_elicitations.get(elicitation_id)

    async def answer_elicitation(
        self, owner: str, chat_id: str, elicitation_id: str, action: str, content: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Sends the user's answer to the agent. None when it is not waiting. The agent then reports an
        `elicitation_resolved` event, which clears it for every watcher. Nothing of it is kept here."""
        turn = self.get(owner, chat_id)
        if turn is None or turn.status != "running" or elicitation_id not in turn.pending_elicitations:
            return None
        return await self._gateway.answer_elicitation(
            turn.agent.url, turn.caller, turn.request_id, elicitation_id, action, content)

    async def discard(self, owner: str, chat_id: str) -> None:
        """The chat is being deleted: stop its turn and forget the replay.
        The task finds no chat to save into and ends quietly."""
        await self.cancel(owner, chat_id)
        turn = self._turns.pop((owner, chat_id), None)
        if turn is not None:
            async with turn.condition:
                turn.condition.notify_all()

    async def discard_account(self, owner: int) -> None:
        for (a, c) in list(self._turns):
            if a == owner:
                await self.discard(a, c)

    async def shutdown(self) -> None:
        tasks = [t.task for t in self._turns.values() if t.task and not t.task.done()]
        tasks = list({*tasks, *self._background})
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    # --- watching ------------------------------------------------------------

    async def subscribe(self, owner: str, chat_id: str, after: int = 0) -> AsyncIterator[dict[str, Any]]:
        """Live events after sequence `after`, ending with the terminal one.
        Starts with a snapshot when older events were already folded away.
        Yields {"type": "ping"} while idle so proxies keep the stream open."""
        turn = self.get(owner, chat_id)
        if turn is None:
            raise TurnNotFound(chat_id)

        async def events() -> AsyncIterator[dict[str, Any]]:
            cursor = after
            oldest = turn.events[0]["sequence"] if turn.events else turn.sequence + 1
            if turn.status == "running" and (cursor == 0 or cursor < oldest - 1):
                snapshot = turn.snapshot()
                cursor = snapshot["sequence"]
                yield snapshot
            while True:
                async with turn.condition:
                    batch = [e for e in turn.events if e["sequence"] > cursor]
                    finished = turn.status != "running"
                    if not batch and not finished:
                        if self._turns.get((owner, chat_id)) is not turn:
                            return  # discarded
                        try:
                            await asyncio.wait_for(turn.condition.wait(), HEARTBEAT_SECONDS)
                        except TimeoutError:
                            yield {"type": "ping"}
                        continue
                for event in batch:
                    cursor = event["sequence"]
                    yield event
                if finished:
                    return

        return events()

    async def _publish(self, turn: Turn, event: dict[str, Any], status: str | None = None) -> None:
        """Adds one event; a terminal one also sets the final status, under
        the same lock, so no watcher sees "finished" without the event."""
        async with turn.condition:
            if turn.status != "running":
                return  # a stopped answer still winding down
            turn.sequence = next(self._sequences)
            kind = event.get("type")
            if kind == "token":
                turn.text += str(event.get("text") or "")
            elif kind == "token_reset":
                turn.text = ""
            elif kind == "step_start":
                turn.activity = str(event.get("label") or event.get("tool") or "")
                turn.record_step(event)
            elif kind == "step_end":
                turn.activity = ""
                turn.record_step(event)
                turn.pending_approvals.pop(str(event.get("id") or ""), None)
                turn.pending_questions.pop(str(event.get("id") or ""), None)
            elif kind in ("agent_start", "agent_end"):
                turn.record_agent(event)
            elif kind == "plan_update":
                turn.record_plan(event)
            elif kind == "approval_request":
                turn.activity = "waiting for your approval"
                turn.record_approval(event)
            elif kind == "approval_resolved":
                turn.activity = ""
                turn.pending_approvals.pop(str(event.get("id") or ""), None)
            elif kind == "question_request":
                turn.activity = "waiting for your answer"
                turn.record_question(event)
            elif kind == "question_resolved":
                turn.activity = ""
                turn.pending_questions.pop(str(event.get("id") or ""), None)
            elif kind == "elicitation_request":
                turn.activity = "waiting for your answer"
                turn.record_elicitation(event)
            elif kind == "elicitation_resolved":
                turn.activity = ""
                turn.pending_elicitations.pop(str(event.get("id") or ""), None)
            elif kind == "summarized":
                turn.activity = ""
            elif kind == "summarizing":
                turn.activity = "summarizing earlier messages"
            turn.events.append({**event, "sequence": turn.sequence})
            if kind in TERMINAL:
                turn.status = status or "failed"
                turn.finished_at = monotonic()
                turn.pending_approvals.clear()
                turn.pending_questions.clear()
                turn.pending_elicitations.clear()
                turn.active_agents.clear()
            turn.condition.notify_all()

    def _expire_finished(self) -> None:
        now = monotonic()
        for key, turn in list(self._turns.items()):
            if turn.finished_at is not None and now - turn.finished_at > self._retention:
                del self._turns[key]

    # --- the work --------------------------------------------------------------

    async def _run(self, turn: Turn) -> None:
        try:
            if turn.requester_token:
                async def refresh(uid):
                    token = await self._requester_refresh(uid)
                    agents = await self._directory.all() if self._directory is not None else []
                    targets = {turn.agent.url, *(agent.url for agent in agents)}
                    await asyncio.gather(*(self._gateway.refresh_requester(url, turn.caller, token) for url in targets))
                    return token
                renewal = RequesterRenewal(self._keyring, turn.owner, turn.requester_token, refresh)
                with requester_token_provider(renewal.token):
                    await renewal.run(self._answer(turn))
            else:
                await self._answer(turn)
        except RequesterRefreshError as error:
            await self._finish(turn, _interrupted(turn.text) + "\n" + str(error), status="failed", error=str(error))
        except asyncio.CancelledError:
            # Stronghold is stopping: keep what streamed, marked as such.
            await asyncio.shield(self._finish(turn, _interrupted(turn.text), status="failed", error=None))
            raise
        except Exception as error:  # A bug here must still end the turn for its watchers.
            if turn.stack_tool_used:
                logger.warning("Turn %s crashed: %s", turn.request_id, type(error).__name__)
                await self._logs.error(turn.owner, "chat.answer", "The answer could not be completed.")
            else:
                logger.exception("turn %s crashed", turn.request_id)
                await self._logs.error(
                    turn.owner, "chat.answer", f"{type(error).__name__}: {error}", traceback.format_exc()
                )
            await self._finish(
                turn, "error: the answer could not be completed", status="failed", error="The answer could not be completed."
            )

    async def _answer(self, turn: Turn) -> None:
        try:
            chat = await self._chats.get(turn.owner, turn.chat_id, include_stack_privacy=True)
        except ChatNotFound:
            return
        messages = chat["messages"]
        turn.stack_tool_used = chat["stack_tool_used"]
        if not messages or messages[-1].get("role") != "user":
            await self._finish(turn, "error: nothing to answer", status="failed", error="Nothing to answer.")
            return
        question = str(messages[-1]["content"])
        turn.question = question
        earlier = [] if turn.options.independent else messages[:-1]

        if earlier:
            earlier = await self._maybe_summarize(turn, earlier, messages[-1])

        if turn.cancel_requested:
            await self._finish(turn, "⏹️ Cancelled.", status="cancelled", error=None, cancelled=True)
            return

        async def on_event(event: dict[str, Any]) -> None:
            if is_private_memory_tool(event.get("tool")):
                turn.stack_tool_used = True
            if turn.cancel_requested:
                return
            if event.get("type") in (
                "token", "token_reset", "step_start", "step_progress", "step_end", "usage",
                "approval_request", "approval_resolved", "question_request", "question_resolved",
                "elicitation_request", "elicitation_resolved",
                "agent_start", "agent_end", "agent_token", "plan_update",
            ):
                await self._publish(turn, _clamped(event))

        notices = [*turn.options.private_skipped, *turn.options.notices]
        if notices:
            await self._publish(turn, {"type": "notice", "notices": [dict(n) for n in notices]})
        await self._compact_stack(turn)
        if turn.cancel_requested:
            await self._finish(turn, "⏹️ Cancelled.", status="cancelled", error=None, cancelled=True)
            return

        turn.asking = True
        try:
            result = await _unless_overdue(turn.stop_overdue, self._gateway.ask(
                turn.agent.url,
                replace(turn.caller, chat_id=turn.chat_id),
                question=question,
                history=summarization.history_for_agent(earlier),
                request_id=turn.request_id,
                caveman=turn.options.caveman,
                on_event=on_event,
                approval_mode="ask" if turn.options.ask_before_tools else "off",
                allowed_tools=list(turn.options.allowed_tools),
                allow_read_only=turn.options.allow_read_only,
                disabled_tools=list(turn.options.disabled_tools),
                ask_user=turn.options.can_ask,
                elicit=turn.options.can_elicit,
                plan=turn.options.plan,
                plan_lean=turn.options.plan_lean,
                exact_context=turn.options.exact_context,
                private_extensions=list(turn.options.private_extensions) or None,
                limits=dict(turn.options.limits) or None,
            ))
        except AgentCallError as error:
            message = "The answer could not be completed." if turn.stack_tool_used else str(error)
            await self._logs.error(turn.owner, "chat.answer", f"{turn.agent.id}: {message}")
            await self._finish(turn, f"error: {message}", status="failed", error=message)
            return
        finally:
            turn.asking = False
        if result is None:
            return  # stopped, and the agent never answered: cancel() already ended the turn

        calls = result.get("tool_calls")
        if isinstance(calls, list) and any(
            isinstance(call, dict) and is_private_memory_tool(call.get("name")) for call in calls
        ):
            turn.stack_tool_used = True

        errors = result.get("private_extension_errors")
        if isinstance(errors, list) and errors:
            await self._publish(
                turn,
                {
                    "type": "notice",
                    "notices": [
                        {k: str(n.get(k) or "")[:300] for k in ("id", "label", "error")}
                        for n in errors[:20]
                        if isinstance(n, dict)
                    ],
                },
            )
        cancelled = bool(result.get("cancelled"))
        response = str(result.get("response") or "")
        content = f"{turn.text}\n\n{response}" if cancelled and turn.text else response
        message = {
            "role": "assistant",
            "content": content,
            # Which of ember's agents answered (the chat's own agent can change later).
            "agent": turn.agent.id,
            **{
                k: result[k]
                for k in ("model", "total_tokens", "input_tokens", "output_tokens", "context_tokens", "context_window")
                if result.get(k) is not None
            },
            **_context_breakdown(result),
            # The whole turn (auto-summary and tool calls included), as in the chat-turn log line.
            "duration_s": round(monotonic() - turn.started_at, 1),
        }
        turn.trace_agents, turn.trace_prompts = _trace_parts(result, turn)
        message.update(_usage_fields(result))
        await self._record_usage(turn, "chat", result)
        await self._finish(turn, message, status="cancelled" if cancelled else "completed", error=None, cancelled=cancelled)

    async def _compact_stack(self, turn: Turn) -> None:
        """Compacts the chat's short-term memory when it is near full. A failure does not stop the turn."""
        if self._compactor is None:
            return
        try:
            view = await self._compactor.view(turn.owner, turn.chat_id)
            if not self._compactor.needs_compaction(view):
                return
            outcome = await self._compactor.compact(turn.owner, turn.chat_id, turn.caller)
        except CompactionError as error:
            if error.result is not None:
                await self._record_usage(turn, "compaction", error.result)
            return
        except Exception as error:  # noqa: BLE001 - memory upkeep must not stop an answer
            logger.info("stack compaction of chat %s skipped: %s", turn.chat_id, type(error).__name__)
            return
        if outcome is not None:
            for result in outcome.results:
                await self._record_usage(turn, "compaction", result)

    async def _maybe_summarize(
        self, turn: Turn, earlier: list[dict[str, Any]], question: dict[str, Any],
    ) -> list[dict[str, Any]]:
        cap = self._usage.max_context_tokens_per_chat
        ratio = self._usage.auto_summarize_ratio
        due = summarization.needs_summary(earlier, cap, ratio)
        cut = len(earlier) if due else None
        if self._directory is not None and not turn.stack_tool_used and summarization.needs_summary(
            earlier, cap, ratio * summarization.EARLY_COMPACTION_RATIO,
        ):
            try:
                proposed, outcome = await summarization.choose_summary_cut(
                    TriageQuestions(self._gateway, self._directory), turn.caller, earlier, question,
                )
                await self._record_usage(turn, "summary", outcome.result)
                if proposed is not None:
                    # At the existing trigger, don't keep most of the active transcript uncompressed.
                    active = summarization.split_prior(earlier)[2]
                    if not due or len(earlier) - proposed <= len(active) // 2:
                        cut = proposed
            except (TriageUnavailable, TriageRejected, TimeoutError):
                pass
        if cut is None or turn.cancel_requested:
            return earlier
        return await self._auto_summarize(turn, earlier, question, cut)

    async def _auto_summarize(
        self, turn: Turn, earlier: list[dict[str, Any]], question: dict[str, Any], cut: int,
    ) -> list[dict[str, Any]]:
        """Summarizes before sending, when the chat's context is nearly full.
        A failure never blocks the turn: the history is then sent as is."""
        await self._publish(turn, {"type": "summarizing"})
        try:
            agent = await self._directory.get(summarization.SUMMARIZER_AGENT_ID) if self._directory else None
            if agent is None:
                raise summarization.SummarizeError("Context summarizer is not running")
            outcome = await summarization.summarize(self._gateway, agent.url, turn.caller, earlier[:cut])
        except summarization.SummarizeError as error:
            logger.info("auto-summarize of chat %s skipped: %s", turn.chat_id, error)
            return earlier
        if outcome is None:
            return earlier
        for result in outcome.results:
            await self._record_usage(turn, "summary", result)
        history = [*outcome.messages, *earlier[cut:]]
        if turn.cancel_requested:  # Stop saved its answer, and a new question may follow: do not overwrite them
            return earlier
        try:
            await self._chats.replace_messages(turn.owner, turn.chat_id, [*history, question])
        except ChatNotFound:
            return earlier
        await self._publish(turn, {"type": "summarized"})
        return history

    async def _record_usage(self, turn: Turn, kind: str, result: dict[str, Any]) -> None:
        rows = stored_rows(result)
        if not rows:
            return
        try:
            await self._usage_service.record(turn.owner, turn.request_id, kind, turn.chat_id, rows)
        except Exception:  # Accounting must not lose the user's answer.
            logger.exception("recording usage of turn %s failed", turn.request_id)

    async def _finish(
        self,
        turn: Turn,
        answer: str | dict[str, Any],
        *,
        status: str,
        error: str | None,
        cancelled: bool = False,
    ) -> None:
        """Appends the answer to the chat as it is now (it may have been
        renamed, or deleted, meanwhile), then ends the turn for watchers.
        Only the first ending counts."""
        if turn.finishing:
            return
        turn.finishing = True
        message = answer if isinstance(answer, dict) else {"role": "assistant", "content": answer}
        message = {**message, "at": message_time()}
        if turn.steps:
            # The step id only matters to a live viewer (snapshot); it is not saved.
            message = {**message, "steps": [{k: v for k, v in s.items() if k != "id"} for s in turn.steps]}
        try:
            current = (await self._chats.get(turn.owner, turn.chat_id))["messages"]
            await self._chats.replace_messages(
                turn.owner, turn.chat_id, [*current, message], agent_id=turn.agent.id,
                stack_tool_used=turn.stack_tool_used,
            )
        except ChatNotFound:
            pass  # deleted while the answer was running
        except asyncio.CancelledError:
            turn.finishing = False  # shutdown cut the save short: _run saves what there is
            raise
        except Exception as save_error:
            if turn.stack_tool_used:
                logger.warning("Saving turn %s failed: %s", turn.request_id, type(save_error).__name__)
            else:
                logger.exception("saving the answer of turn %s failed", turn.request_id)
        terminal: dict[str, Any] = (
            {"type": "error", "message": error}
            if error is not None
            else {"type": "final", "message": with_cost(message, self._pricing), "cancelled": cancelled}
        )
        await self._publish(turn, terminal, status)
        if turn.question:
            await self._trace(turn, message, status)

    async def _trace(self, turn: Turn, message: dict[str, Any], status: str) -> None:
        """One chat-turn log line per answered question (port of chat_app's
        chat traces): the question, who answered and how long it took."""
        elapsed = round(monotonic() - turn.started_at, 1)
        question = "Chat turn" if turn.stack_tool_used else " ".join(turn.question.split())
        question = question if len(question) <= 80 else question[:79] + "…"
        details = {
            "chat_id": turn.chat_id,
            "agent": turn.agent.id,
            "status": status,
            "model": message.get("model"),
            "total_tokens": message.get("total_tokens"),
        }
        if not turn.stack_tool_used:
            details["response"] = str(message.get("content", ""))[:TRACE_RESPONSE_MAX]
        if turn.trace_agents:
            details["agents"] = turn.trace_agents
        await self._logs.chat_trace(
            turn.owner,
            f"{question} → {turn.agent.id}/{message.get('model') or status}, {elapsed}s",
            json.dumps(details, ensure_ascii=False, indent=2),
            json.dumps(turn.trace_prompts, ensure_ascii=False) if turn.trace_prompts and not turn.stack_tool_used else None,
        )


async def _unless_overdue(overdue: asyncio.Event, call: Coroutine[Any, Any, dict[str, Any]]) -> dict[str, Any] | None:
    """`call`'s result, or None once `overdue` is set first. A given-up call is cancelled but not awaited:
    closing a session to a lost agent can hang just as the call did."""
    task = asyncio.ensure_future(call)
    waiter = asyncio.ensure_future(overdue.wait())
    try:
        await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
        return task.result() if task.done() else None
    finally:
        waiter.cancel()
        task.cancel()  # does nothing to a finished call
        task.add_done_callback(lambda done: done.cancelled() or done.exception())


def _clip_prompt(messages: Any) -> dict[str, Any]:
    """The newest messages of one agent's prompt that fit TRACE_PROMPT_MAX characters;
    `truncated` says whether anything was cut."""
    kept: list[dict[str, str]] = []
    budget = TRACE_PROMPT_MAX
    truncated = False
    for message in reversed(messages if isinstance(messages, list) else []):
        if not isinstance(message, dict):
            continue
        content = str(message.get("content") or "")
        if budget <= 0:
            truncated = True
            break
        if len(content) > budget:
            content, truncated = content[-budget:], True
        budget -= len(content)
        kept.append({"role": str(message.get("role") or "")[:20], "content": content})
    return {"messages": kept[::-1], "truncated": truncated}


def _trace_parts(result: dict[str, Any], turn: Turn) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """For the chat-turn log: one entry per agent that ran (who, where, tokens, timing,
    tools) and, in the same order, the prompt it received. The prompts are kept apart
    because only some admins may read them."""
    agents: list[dict[str, Any]] = []
    prompts: list[dict[str, Any]] = []
    # Router narrowing can produce several voter calls per decision. Billing
    # already consumes all usage rows; retain their diagnostics beyond the
    # smaller chat-message display limit as well.
    for entry in (result.get("agent_usage") or [])[:64]:
        if not isinstance(entry, dict):
            continue
        agent_id = str(entry.get("agent_id") or entry.get("provider_id") or "unknown")[:120]
        delegated_by = entry.get("delegated_by")
        # Steps of the answering agent carry no agent_id; a delegate's steps carry its own.
        tools = [
            s["tool"] for s in turn.steps
            if (s.get("agent_id") == agent_id if delegated_by else not s.get("agent_id"))
        ][:TRACE_TOOLS_MAX]
        info = {
            "agent_id": agent_id,
            "agent_label": str(entry.get("agent_label") or "")[:AGENT_LABEL_MAX] or None,
            "delegated_by": str(delegated_by)[:120] if delegated_by else None,
            "provider_id": entry.get("provider_id"),
            "gateway": entry.get("gateway"),
            "model": entry.get("model"),
            "model_tier": entry.get("model_tier"),
            "reasoning_effort": entry.get("reasoning_effort"),
            "input_tokens": entry.get("input_tokens"),
            "cached_input_tokens": entry.get("cached_input_tokens"),
            "output_tokens": entry.get("output_tokens"),
            "total_tokens": entry.get("total_tokens"),
            "started_at": entry.get("started_at"),
            "finished_at": entry.get("finished_at"),
            "tools": tools,
        }
        routing = entry.get("routing")
        if agent_id == "router" and isinstance(routing, dict):
            safe = {k: routing[k] for k in ("ok", "agent_uncertain", "size_uncertain")
                    if isinstance(routing.get(k), bool)}
            for key in ("reason", "agent_choice", "size_choice", "policy_revision"):
                if isinstance(routing.get(key), str):
                    safe[key] = routing[key][:100]
            if isinstance(routing.get("duration_ms"), int) and routing["duration_ms"] >= 0:
                safe["duration_ms"] = routing["duration_ms"]
            trace = routing.get("trace")
            if isinstance(trace, list):
                safe["trace"] = [{"question": q.get("question"), "rounds": [
                    {k: v for k, v in r.items() if k in {
                        "step", "choice", "probabilities", "confidence", "threshold", "options", "eliminated", "failed"}}
                    for r in q.get("rounds", [])[:20] if isinstance(r, dict)]}
                    for q in trace[:2] if isinstance(q, dict) and q.get("question") in ("agent", "size")
                    and isinstance(q.get("rounds", []), list)]
            info["routing"] = safe
        agents.append({k: v for k, v in info.items() if v is not None})
        prompts.append(_clip_prompt(entry.get("prompt")))
    if not any(p["messages"] for p in prompts):
        prompts = []
    return agents, prompts


def _clamped(event: dict[str, Any]) -> dict[str, Any]:
    """A delegated agent's question and streamed text are shown to browsers: cap them."""
    kind = event.get("type")
    if kind == "agent_start" and isinstance(event.get("question"), str):
        return {**event, "question": event["question"][:AGENT_QUESTION_MAX]}
    if kind == "agent_token" and isinstance(event.get("text"), str):
        return {**event, "text": event["text"][:AGENT_TEXT_MAX]}
    if kind == "elicitation_request":
        return elicitation_events.clamp_request(event)
    if kind == "question_request":
        return {**event, "questions": question_answers.clamp_questions(event.get("questions"))}
    if kind == "plan_update":
        raw = event.get("items")
        items = [
            {"text": item["text"][:300], "status": item["status"]}
            for item in (raw[:50] if isinstance(raw, list) else [])
            if isinstance(item, dict) and isinstance(item.get("text"), str)
            and item.get("status") in ("pending", "in_progress", "done")
        ]
        return {**event, "items": items}
    return event


def _interrupted(text: str) -> str:
    note = "⚠️ Interrupted: Stronghold stopped before the answer finished."
    return f"{text}\n\n{note}" if text else note
