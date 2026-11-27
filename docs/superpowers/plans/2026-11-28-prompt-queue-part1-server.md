# Prompt Queue Part 1 (Stronghold and Portcullis) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Run it straight through in the current checkout and report once at the end.

**Goal:** Stronghold keeps a prompt queue per chat and starts the next prompt when an answer succeeds; Portcullis passes the queue routes through and tells Stronghold the account's current permissions.

**Architecture:** A queue store keeps one Treasury document per chat. The code that starts a turn moves out of the start route into a `TurnStarter`, which the route and a new `PromptQueue` service both use. The turn registry calls `PromptQueue.after` as an answer ends, while the old turn still counts as running, and publishes the final event inside the queue's per-chat lock.

**Tech Stack:** Python 3.12, FastAPI, Pydantic, asyncio, pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-prompt-queue-design.md` (delivery part 1). The long wait and the `waited` pause reason belong to part 2; Ember belongs to part 3.

## Global Constraints

- A chat's queue holds at most 10 prompts and at most 2 MB of text. Full: 409 "The queue holds 10 prompts. Remove one first." Over 2 MB: 413.
- A prompt leaves the queue only after the chat saved it.
- A stopped or failed answer, a restart, a usage limit, a refused account, an unreachable service or an unsaved prompt pauses the queue. Pause reason codes: `stopped`, `failed`, `restart`, `limit`, `refused`, `unavailable`, `unsaved`.
- Permissions, forced approval, tool access, switched-off agents, private extensions, response limits and usage limits are read when a prompt runs.
- Portcullis issues a token only while an answer of the account is running. A browser can never set the `trusted` block.
- Commands run from the app folder: `cd apps/<app> && UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q -p no:warnings <files>`.
- Run only the tests each task names, once. No baseline run, no full suite, no worktree, no branch. Commit once, at the end.

## File Structure

| File | Holds |
|---|---|
| `apps/stronghold/src/chats/queue_store.py` (new) | The queue document: read, write, limits, per-chat lock |
| `apps/stronghold/src/turns/requests.py` (new) | `Trusted`, `TurnOptionsIn`, `TurnRequest`, moved out of the routes |
| `apps/stronghold/src/turns/starter.py` (new) | Checks, saves the question, builds options, launches |
| `apps/stronghold/src/turns/prompt_queue.py` (new) | Queue actions, running the next prompt, pausing |
| `apps/stronghold/src/turns/queue_routes.py` (new) | `/turns/{chat_id}/queue` routes |
| `apps/stronghold/src/turns/engine.py` | `queued` flag, follow-up hook, `next` on the final event |
| `apps/stronghold/src/platform.py` | `credentials()` with the account's permissions |

---

### Task 1: Queue storage

**Files:**
- Create: `apps/stronghold/src/chats/queue_store.py`
- Modify: `apps/stronghold/src/schema/models.py`, `apps/stronghold/src/schema/catalog.py`, `apps/stronghold/src/chats/store.py`
- Test: `apps/stronghold/tests/test_prompt_queue_store.py`

**Interfaces:**
- Produces: `ChatQueueStore(store)` with `lock(owner, chat_id) -> asyncio.Lock`, `read(owner, chat_id) -> dict`, `write(owner, chat_id, state)`, `delete(owner, chat_id)`, `texts(owner, chat_id) -> list[str]`, static `added(state, text, options) -> dict`; a state is `{"items": [{"id","text","options","queued_at"}], "paused": None | {"reason","message"}, "holds_files": bool}`.
- Produces: `public(state) -> dict`, `QUEUE`, `MAX_ITEMS`, `MAX_BYTES`, `QueueFull`, `QueueTooLarge`, `ItemGone`, `OrderMismatch`.
- Produces: `ChatStore(store, shares, holds=None, queues=None)` and `ChatStore.hold_files(owner, chat_id)`.

- [ ] **Step 1: Write the failing test**

`apps/stronghold/tests/test_prompt_queue_store.py`:

```python
"""The stored prompt queue of a chat: its limits, and what removing the chat does to it."""

from __future__ import annotations

import pytest

from src.chats.file_holds import ChatFileHolds
from src.chats.queue_store import MAX_BYTES, QUEUE, ChatQueueStore, QueueFull, QueueTooLarge, public
from src.chats.store import ChatStore
from src.shares.store import ShareStore
from tests.conftest import FakeDbGateway

OWNER, CHAT = "u-1", "chat-0001"
FILE_ID = "f_" + "a" * 32


async def test_a_queue_holds_ten_prompts_and_two_megabytes() -> None:
    queues = ChatQueueStore(FakeDbGateway())
    state = await queues.read(OWNER, CHAT)
    for number in range(10):
        state = queues.added(state, f"prompt {number}", {"plan": True})

    with pytest.raises(QueueFull):
        queues.added(state, "one more", {})
    with pytest.raises(QueueTooLarge):
        queues.added({**state, "items": []}, "é" * (MAX_BYTES // 2 + 1), {})
    assert [item["text"] for item in public(state)["items"]][:2] == ["prompt 0", "prompt 1"]
    assert "options" not in public(state)["items"][0]


async def test_an_empty_queue_leaves_no_document_unless_it_named_a_file() -> None:
    db = FakeDbGateway()
    queues = ChatQueueStore(db)
    state = queues.added(await queues.read(OWNER, CHAT), "hello", {})
    await queues.write(OWNER, CHAT, {**state, "paused": {"reason": "failed", "message": "x"}})

    await queues.write(OWNER, CHAT, {**(await queues.read(OWNER, CHAT)), "items": []})

    assert (QUEUE, f"{OWNER}:{CHAT}") not in db.records


async def test_removing_a_chat_removes_its_queue_and_releases_queued_files() -> None:
    db = FakeDbGateway()
    queues, holds = ChatQueueStore(db), ChatFileHolds(db)
    chats = ChatStore(db, ShareStore(db), holds, queues)
    await chats.put(OWNER, CHAT, "Chat", None, [{"role": "user", "content": "hi"}])
    state = queues.added(await queues.read(OWNER, CHAT), f"read {FILE_ID}", {})
    await queues.write(OWNER, CHAT, state)

    await chats.hold_files(OWNER, CHAT)
    assert [doc["file_ids"] for doc in await holds.pending()] == [[FILE_ID]]
    await queues.write(OWNER, CHAT, {**state, "items": []})  # the prompt is removed before it runs
    await chats.delete(OWNER, CHAT)

    assert [doc["op"] for doc in await holds.pending()] == ["release"]
    assert (QUEUE, f"{OWNER}:{CHAT}") not in db.records
```

- [ ] **Step 2: Write the store**

`apps/stronghold/src/chats/queue_store.py`:

```python
"""The prompts waiting behind a chat's running answer: one Treasury document per chat.

A caller that reads and then writes holds `lock` for that chat."""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

from src.chats.file_refs import file_ids
from src.clock import utcnow
from src.document_store import DocumentStore
from src.schema.models import ChatQueueDoc, checked

QUEUE = "chat_queues"
MAX_ITEMS = 10
MAX_BYTES = 2 * 1024 * 1024

Queue = dict[str, Any]


class QueueFull(Exception):
    """The queue already holds MAX_ITEMS prompts."""


class QueueTooLarge(Exception):
    """The queued text would pass MAX_BYTES."""


class ItemGone(Exception):
    """No queued prompt with this id: it started or was removed."""


class OrderMismatch(Exception):
    """The new order does not name exactly the queued prompts."""


def public(state: Queue) -> Queue:
    """What a browser sees: no options and no bookkeeping."""
    return {
        "items": [{k: item[k] for k in ("id", "text", "queued_at")} for item in state["items"]],
        "paused": state["paused"],
    }


class ChatQueueStore:
    def __init__(self, store: DocumentStore) -> None:
        self._store = store
        self._locks: dict[str, asyncio.Lock] = {}

    def lock(self, owner: str, chat_id: str) -> asyncio.Lock:
        return self._locks.setdefault(f"{owner}:{chat_id}", asyncio.Lock())

    async def read(self, owner: str, chat_id: str) -> Queue:
        doc = await self._store.get(QUEUE, f"{owner}:{chat_id}")
        if doc is None:
            return {"items": [], "paused": None, "holds_files": False}
        return {k: doc[k] for k in ("items", "paused", "holds_files")}

    async def write(self, owner: str, chat_id: str, state: Queue) -> None:
        """An empty queue is not paused, and is kept only while it must remember that it named a file."""
        key = f"{owner}:{chat_id}"
        if not state["items"]:
            state = {**state, "paused": None}
            if not state["holds_files"]:
                await self._store.delete(QUEUE, key)
                return
        await self._store.put(QUEUE, key, checked(ChatQueueDoc, {"key": key, "owner": owner, "chat_id": chat_id, **state}))

    async def delete(self, owner: str, chat_id: str) -> None:
        await self._store.delete(QUEUE, f"{owner}:{chat_id}")

    async def texts(self, owner: str, chat_id: str) -> list[str]:
        return [item["text"] for item in (await self.read(owner, chat_id))["items"]]

    @staticmethod
    def added(state: Queue, text: str, options: dict[str, Any]) -> Queue:
        if len(state["items"]) >= MAX_ITEMS:
            raise QueueFull
        if sum(len(t.encode("utf-8")) for t in [text, *(i["text"] for i in state["items"])]) > MAX_BYTES:
            raise QueueTooLarge
        item = {"id": secrets.token_hex(8), "text": text, "options": options, "queued_at": utcnow().isoformat()}
        named = bool(file_ids([{"role": "user", "content": text}]))
        return {**state, "items": [*state["items"], item], "holds_files": state["holds_files"] or named}
```

In `apps/stronghold/src/schema/models.py`, add above `class ShareDoc(Doc):`:

```python
class ChatQueueDoc(Doc):
    """`chat_queues`: the prompts waiting behind a chat's running answer."""

    chat_id: str = Field(min_length=1)
    items: list[dict[str, Any]]
    paused: dict[str, str] | None
    holds_files: bool


```

In `apps/stronghold/src/schema/catalog.py`, add `ChatQueueDoc` to the `src.schema.models` import and add below the `chat_file_holds` line:

```python
    Collection("chat_queues", "chats", "<owner uid>:<chat id>", ChatQueueDoc, "/chats/accounts/{uid}"),
```

- [ ] **Step 3: Teach `ChatStore` about queues**

In `apps/stronghold/src/chats/store.py`:

Add the import `from src.chats.queue_store import QUEUE, ChatQueueStore`.

Replace the constructor:

```python
class ChatStore:
    def __init__(self, store: DocumentStore, shares: ShareStore, holds: ChatFileHolds | None = None,
                 queues: ChatQueueStore | None = None) -> None:
        self._store = store
        self._shares = shares
        self._holds = holds
        self._queues = queues
```

(keep any further lines the constructor already has).

Replace `_save_messages` and add the two methods after it:

```python
    async def _save_messages(self, doc: dict[str, Any], messages: list[ChatMessage]) -> None:
        """Saves a transcript and queues the holds on the files it and the chat's queued prompts mention."""
        ids = await self._file_ids(doc["owner"], doc["chat_id"], messages)
        if ids:
            doc["holds_files"] = True  # so removing this chat releases them
        await self._save(doc, messages)
        if ids:
            await self._queue(self._holds.hold(doc["owner"], doc["chat_id"], ids))

    async def _file_ids(self, owner: str, chat_id: str, messages: list[ChatMessage]) -> list[str]:
        """Every file a hold call must name: a newer call replaces an older one, so it names all of them."""
        if not self._holds:
            return []
        queued = await self._queues.texts(owner, chat_id) if self._queues else []
        return file_ids([*messages, *({"role": "user", "content": text} for text in queued)])

    async def hold_files(self, owner: str, chat_id: str) -> None:
        """Keeps the files a newly queued prompt mentions. The chat itself is not rewritten:
        its running answer may be saving it."""
        messages = (await self.get(owner, chat_id))["messages"]
        ids = await self._file_ids(owner, chat_id, messages)
        if ids:
            await self._queue(self._holds.hold(owner, chat_id, ids))
```

Replace the loop of `_remove`:

```python
        for chat_id in chat_ids:
            doc = await self._store.get(CHATS, _key(owner, chat_id)) if self._holds else None
            queued_files = await self._drop_queue(owner, chat_id)
            await self._store.delete(MESSAGES, _key(owner, chat_id))
            await self._store.delete(CHATS, _key(owner, chat_id))
            if doc is not None and (doc.get("holds_files") or queued_files):
                await self._queue(self._holds.release(owner, chat_id))
```

Add after `_remove`:

```python
    async def _drop_queue(self, owner: str, chat_id: str) -> bool:
        """Removes the chat's queue; True when it had named a file."""
        if self._queues is None:
            return False
        async with self._queues.lock(owner, chat_id):
            named = (await self._queues.read(owner, chat_id))["holds_files"]
            await self._queues.delete(owner, chat_id)
        return named
```

In `purge_owner`, replace the `held = ...` line and the collection tuple:

```python
        held = self._holds is not None and (
            any(d.get("holds_files") for d in await self._all(CHATS, owner))
            or any(d.get("holds_files") for d in await self._all(QUEUE, owner))
        )
        for collection in (MESSAGES, CHATS, FOLDERS, QUEUE):
```

- [ ] **Step 4: Run the tests**

Run: `cd apps/stronghold && UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q -p no:warnings tests/test_prompt_queue_store.py tests/test_chat_file_holds.py tests/test_schema.py tests/test_chats.py`
Expected: PASS.

---

### Task 2: One turn starter

Moves the start logic out of the route without changing what the route does, and lets a turn be marked as queued.

**Files:**
- Create: `apps/stronghold/src/turns/requests.py`, `apps/stronghold/src/turns/starter.py`
- Modify: `apps/stronghold/src/turns/routes.py`, `apps/stronghold/src/turns/engine.py`, `apps/stronghold/src/api.py`
- Test: existing `tests/test_turns.py`, `tests/test_turn_extras.py`, `tests/test_turn_extensions.py`, `tests/test_usage_allowances.py`

**Interfaces:**
- Produces: `Trusted(forced_approval: bool = True, tools_execute: bool = False)`, `TurnOptionsIn`, `TurnRequest(TurnOptionsIn)`.
- Produces: `TurnRefused(HTTPException)` with `.reason` in `{"busy","limit","unavailable","unsaved"}`; `Prepared(chat, agent, options)`;
  `TurnStarter.prepare(who, chat_id, body, *, queued=False, on_saved=None) -> Prepared`; `TurnStarter.launch(who, chat_id, prepared, token="") -> Turn`.
- Produces: `TurnOptions.queued: bool`; `TurnRegistry.start(owner, chat_id, agent, caller, options=None, token="")`.

- [ ] **Step 1: Move the request models**

`apps/stronghold/src/turns/requests.py`:

```python
"""What Portcullis sends to start a turn, or to queue one."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

TITLE_MAX = 120
# Room for a question plus a few attached files' text (20k characters each).
QUESTION_MAX = 200_000
MAX_ALLOWED_TOOLS = 200
_TOOL_NAME = re.compile(r"[A-Za-z0-9_.\-]{1,120}")


class Trusted(BaseModel):
    """What Portcullis alone knows. Defaults are the safe side: every tool asks, no extension, no auto-save."""

    forced_approval: bool = True
    tools_execute: bool = False


class TurnOptionsIn(BaseModel):
    """The browser's choices for one question; a queued question keeps them."""

    caveman: bool = False
    independent: bool = False
    # None uses the chat's saved preference.
    plan: bool = True
    plan_lean: bool = True
    exact_context: bool = False
    ask_before_tools: bool = False
    allowed_tools: list[str] = Field(default_factory=list, max_length=MAX_ALLOWED_TOOLS)
    allow_read_only: bool = False
    can_ask: bool = False
    can_elicit: bool = False

    @field_validator("allowed_tools")
    @classmethod
    def tool_names(cls, names: list[str]) -> list[str]:
        bad = [n for n in names if not _TOOL_NAME.fullmatch(n)]
        if bad:
            raise ValueError(f"not a tool name: {bad[0][:64]!r}")
        return names


class TurnRequest(TurnOptionsIn):
    question: str = Field(min_length=1, max_length=QUESTION_MAX)
    # Used only when this turn creates the chat.
    title: str | None = Field(default=None, max_length=TITLE_MAX)
    # Regenerate / edit: index of the user question this one replaces; it and everything after it are dropped.
    truncate_to: int | None = Field(default=None, ge=0)
    trusted: Trusted = Field(default_factory=Trusted)
```

- [ ] **Step 2: Write the starter**

`apps/stronghold/src/turns/starter.py`:

```python
"""Starts a turn: the checks, the question saved to the chat, the options built.

The start route and the prompt queue both go through here, so a queued prompt meets the same checks."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status

from src.agents.accounts import AccountAgentService
from src.agents.directory import AgentDirectory, AgentEntry
from src.agents.gateway import Caller
from src.chats.store import ChatLimitError, ChatNotFound, ChatStore, message_time
from src.document_store import DbGatewayError, DocumentStore
from src.extensions.service import UserExtensionService
from src.requester import Requester
from src.tuning.limits import LimitsStore
from src.turns.engine import TooManyTurns, Turn, TurnConflict, TurnOptions, TurnRegistry
from src.turns.requests import TurnRequest
from src.usage.limits import limit_reached
from src.usage.service import LimitBlock, UsageService

NO_AGENT_RUNNING = "No agent is running"
BUSY = "An answer is still being written for this chat"
TOO_MANY = "Too many answers running at once - wait for one to finish"
USAGE_DOWN = "Usage storage is unavailable"


class TurnRefused(HTTPException):
    """A turn that may not start. `reason` is why a queue pauses on it."""

    def __init__(self, reason: str, status_code: int, detail: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(status_code, detail, headers=headers)
        self.reason = reason


@dataclass(frozen=True)
class Prepared:
    """A turn ready to launch: its question is saved."""

    chat: dict[str, Any]
    agent: AgentEntry
    options: TurnOptions


def _limit(block: LimitBlock) -> TurnRefused:
    error = limit_reached(block)
    return TurnRefused("limit", error.status_code, error.detail, error.headers)


def _clean_title(title: str) -> str:
    return " ".join(title.split()) or "Chat"


def _replaced_from(existing: list[dict[str, Any]], index: int) -> list[dict[str, Any]]:
    """`existing` up to (not including) `index`, which must be a question the user typed."""
    target = existing[index] if index < len(existing) else None
    if target is None or target.get("role") != "user" or target.get("kind"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Only a question you typed can be regenerated or edited")
    return existing[:index]


class TurnStarter:
    def __init__(self, chats: ChatStore, turns: TurnRegistry, directory: AgentDirectory, usage: UsageService,
                 store: DocumentStore, box: Any) -> None:
        self._chats, self._turns, self._directory = chats, turns, directory
        self._usage, self._store, self._box = usage, store, box

    async def prepare(
        self, who: Requester, chat_id: str, body: TurnRequest, *, queued: bool = False,
        on_saved: Callable[[], Awaitable[None]] | None = None,
    ) -> Prepared:
        """Checks the limits, saves the question and builds the options. A queued turn is prepared while the
        turn before it still runs, so it does not look for a free slot, and it never creates a chat."""
        agent = await self._directory.entry()
        if agent is None:
            raise TurnRefused("unavailable", status.HTTP_503_SERVICE_UNAVAILABLE, NO_AGENT_RUNNING)
        if not queued and self._turns.is_running(who.uid, chat_id):
            raise TurnRefused("busy", status.HTTP_409_CONFLICT, BUSY)
        try:
            admission = await self._usage.admission(who.uid)
        except DbGatewayError as error:
            raise TurnRefused("unavailable", status.HTTP_503_SERVICE_UNAVAILABLE, USAGE_DOWN) from error
        if admission.block is not None and not admission.spend:
            raise _limit(admission.block)
        chat = await self._save_question(who.uid, chat_id, body, agent.id, queued)
        if on_saved is not None:
            await on_saved()
        switched_off = await self._switched_off_agents(who)
        private_items, private_skipped = await self._private_extensions(who)
        try:
            if not queued:
                self._turns.ensure_capacity(who.uid, chat_id)  # before spending: no reset for a turn that cannot start
        except TurnConflict as error:
            raise TurnRefused("busy", status.HTTP_409_CONFLICT, BUSY) from error
        except TooManyTurns as error:
            raise TurnRefused("busy", status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY) from error
        notices: tuple[dict[str, str], ...] = ()
        if admission.block is not None:
            try:
                admitted = await self._usage.admit(who.uid)
            except DbGatewayError as error:
                raise TurnRefused("unavailable", status.HTTP_503_SERVICE_UNAVAILABLE, USAGE_DOWN) from error
            if admitted.block is not None:
                raise _limit(admitted.block)
            if admitted.notice:
                notices = ({"id": "usage-reset", "label": "", "error": "", "message": admitted.notice},)
        forced, trusted = body.trusted.forced_approval, body.trusted
        options = TurnOptions(
            limits=await self._own_limits(who),
            caveman=body.caveman,
            independent=body.independent,
            plan=body.plan,
            plan_lean=body.plan_lean,
            exact_context=body.exact_context,
            ask_before_tools=body.ask_before_tools or forced,
            allowed_tools=() if forced else tuple(dict.fromkeys(body.allowed_tools)),
            allow_read_only=body.allow_read_only and body.ask_before_tools and not forced,
            disabled_tools=tuple("agent:" + agent_id for agent_id in switched_off) if trusted.tools_execute else ("*",),
            can_ask=body.can_ask,
            can_elicit=body.can_elicit,
            private_extensions=private_items,
            private_skipped=private_skipped,
            notices=notices,
            queued=queued,
        )
        return Prepared(chat, agent, options)

    def launch(self, who: Requester, chat_id: str, prepared: Prepared, token: str = "") -> Turn:
        caller = Caller(username=who.username, email=who.email, uid=who.uid)
        try:
            return self._turns.start(who.uid, chat_id, prepared.agent, caller, prepared.options, token=token)
        except TurnConflict as error:
            raise TurnRefused("busy", status.HTTP_409_CONFLICT, BUSY) from error
        except TooManyTurns as error:
            raise TurnRefused("busy", status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY) from error

    async def _save_question(
        self, uid: str, chat_id: str, body: TurnRequest, agent_id: str, queued: bool
    ) -> dict[str, Any]:
        question = {"role": "user", "content": body.question, "at": message_time()}
        try:
            try:
                existing = (await self._chats.get(uid, chat_id))["messages"]
                if body.truncate_to is not None:
                    existing = _replaced_from(existing, body.truncate_to)
                return await self._chats.replace_messages(uid, chat_id, [*existing, question], agent_id=agent_id)
            except ChatNotFound:
                if queued or body.truncate_to is not None:
                    raise TurnRefused("unsaved", status.HTTP_404_NOT_FOUND, "Chat not found") from None
                title = _clean_title(body.title or body.question[:60])
                return await self._chats.put(uid, chat_id, title, agent_id, [question])
        except ChatLimitError as error:
            raise TurnRefused("unsaved", status.HTTP_413_CONTENT_TOO_LARGE, str(error)) from error

    async def _own_limits(self, who: Requester) -> dict[str, int]:
        """The account's own response limits. Without them the turn still runs, on the admin's values."""
        try:
            return await LimitsStore(self._store).get(who.uid)
        except DbGatewayError:
            return {}

    async def _switched_off_agents(self, who: Requester) -> list[str]:
        """Closed on failure: an empty list would quietly offer agents the account switched off."""
        try:
            return await AccountAgentService(self._store, who.uid).disabled(await self._directory.known_ids())
        except DbGatewayError as error:
            raise TurnRefused(
                "unavailable", status.HTTP_503_SERVICE_UNAVAILABLE, "Account agents storage is unavailable"
            ) from error

    async def _private_extensions(self, who: Requester) -> tuple[tuple[dict, ...], tuple[dict, ...]]:
        """(extensions for Legion, notices). On any failure: none, and a notice saying why."""
        try:
            turn = await UserExtensionService(self._store, who.uid, self._box).enabled_for_turn()
            return tuple(turn.items), tuple(turn.skipped)
        except DbGatewayError:
            return (), ({"id": "private", "label": "Private extensions", "error": "Private extensions storage is unavailable"},)
```

- [ ] **Step 3: Slim the route**

In `apps/stronghold/src/turns/routes.py`:

1. Delete the classes `Trusted` and `TurnRequest`, the constants `NO_AGENT_RUNNING`, `TITLE_MAX`, `QUESTION_MAX`, `MAX_ALLOWED_TOOLS`, `_TOOL_NAME`, and the functions `_clean_title`, `_replaced_from`, `_own_limits`, `_switched_off_agents`, `_private_extensions`.
2. Add the imports:

```python
from src.turns.requests import Trusted, TurnRequest
from src.turns.starter import BUSY, TurnStarter
```

3. Replace `_busy`:

```python
def _busy() -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, BUSY)
```

4. Add after `get_turns`:

```python
def get_starter(request: Request) -> TurnStarter:
    return request.app.state.starter
```

5. Replace the whole `start_turn` function:

```python
@router.post("/{chat_id}", status_code=status.HTTP_202_ACCEPTED)
async def start_turn(
    body: TurnRequest, chat_id: str = ChatId, who: Requester = Depends(current_requester),
    starter: TurnStarter = Depends(get_starter),
) -> dict[str, Any]:
    """Saves the question and starts answering it. The answer keeps going (and is saved) even if the
    browser leaves; watch it via /events."""
    prepared = await starter.prepare(who, chat_id, body)
    turn = starter.launch(who, chat_id, prepared)
    return {"chat": _details(prepared.chat, running=True), "sequence": turn.sequence}
```

6. Remove imports that are now unused (`AccountAgentService`, `UserExtensionService`, `LimitsStore`, `DocumentStore`, `message_time`, `TooManyTurns`, `TurnConflict`, `TurnOptions`, `re`, `field_validator`), keeping any the file still uses. `Trusted` stays imported because `ApprovalRequest` uses it.

- [ ] **Step 4: Engine and wiring**

In `apps/stronghold/src/turns/engine.py`, add to `TurnOptions` after `notices`:

```python
    # Started from the chat's prompt queue.
    queued: bool = False
```

Replace the signature and the `Turn(...)` construction in `TurnRegistry.start`:

```python
    def start(
        self, owner: str, chat_id: str, agent: AgentEntry, caller: Caller, options: TurnOptions | None = None,
        token: str = "",
    ) -> Turn:
        """Starts answering the chat's last message (the caller saved the
        question first). Returns at once; the work runs as a task. `token` is
        given when no request carries one: a queued turn."""
        self.ensure_capacity(owner, chat_id)
        turn = Turn(owner=owner, chat_id=chat_id, agent=agent, caller=caller, options=options or TurnOptions(),
                    requester_token=token or current_requester_token() or caller.requester_token)
```

In `apps/stronghold/src/api.py`, add `from src.turns.starter import TurnStarter`, and add after the `app.state.turns = TurnRegistry(...)` statement:

```python
        app.state.starter = TurnStarter(
            app.state.chats, app.state.turns, app.state.agents, app.state.usage, app.state.store, app.state.box)
```

- [ ] **Step 5: Run the tests**

Run: `cd apps/stronghold && UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q -p no:warnings tests/test_turns.py tests/test_turn_extras.py tests/test_turn_extensions.py tests/test_usage_allowances.py`
Expected: PASS, unchanged behaviour.

---

### Task 3: The queue runs

**Files:**
- Create: `apps/stronghold/src/turns/prompt_queue.py`, `apps/stronghold/src/turns/queue_routes.py`
- Modify: `apps/stronghold/src/turns/engine.py`, `apps/stronghold/src/turns/routes.py`, `apps/stronghold/src/platform.py`, `apps/stronghold/src/api.py`, `apps/stronghold/tests/conftest.py`
- Test: `apps/stronghold/tests/test_prompt_queue.py`

**Interfaces:**
- Consumes: Task 1's store and exceptions; Task 2's `TurnStarter`, `TurnRequest`, `Trusted`.
- Produces: `Credentials(token, forced_approval, tools_execute, chat)`, `AccountRefused(PlatformError)`, `PortcullisClient.credentials(uid)`.
- Produces: `TurnRegistry.follow_up: Callable[[Turn, str], AsyncContextManager[Callable[[], object] | None]] | None`.
- Produces: routes under `/turns/{chat_id}/queue`; add and resume answer `{"queue", "started"}` plus `"chat"` and `"sequence"` when a turn started.

- [ ] **Step 1: Write the failing test**

In `apps/stronghold/tests/conftest.py`, in `FakePlatform.__init__` add:

```python
        # What Portcullis says about forced approval to a queued turn.
        self.forced = False
```

and add after `requester_token`:

```python
    async def credentials(self, uid):
        from src.platform import AccountRefused, Credentials

        permissions = await self.permissions(uid)
        if permissions is None:
            raise AccountRefused("refused")
        return Credentials(await self.requester_token(uid), self.forced,
                           "tools.execute" in permissions, "chat.use" in permissions)
```

`apps/stronghold/tests/test_prompt_queue.py`:

```python
"""The prompt queue: prompts behind a running answer, run by Stronghold, paused when one goes wrong."""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from src.usage.settings import UsageSettings
from tests.test_turns import chat, events, new_id, running, start, wait_until
from tests.turn_agent import TurnAgent

TRUSTED = {"forced_approval": False, "tools_execute": True}


@pytest.fixture
def agent() -> TurnAgent:
    return TurnAgent()


def add(client: TestClient, chat_id: str, question: str, **extra):
    return client.post(f"/turns/{chat_id}/queue", json={"question": question, "trusted": TRUSTED, **extra})


def queue(client: TestClient, chat_id: str) -> dict:
    return client.get(f"/turns/{chat_id}/queue").json()


def resume(client: TestClient, chat_id: str):
    return client.post(f"/turns/{chat_id}/queue/resume", json={"trusted": TRUSTED})


def held_turn(client: TestClient, agent: TurnAgent, question: str = "one") -> str:
    """A chat whose first answer waits until the test releases it."""
    agent.hold, agent.gate = True, None
    chat_id = new_id()
    assert start(client, chat_id, question).status_code == 202
    wait_until(lambda: agent.gate is not None)
    return chat_id


def finish(client: TestClient, agent: TurnAgent, chat_id: str) -> None:
    agent.hold = False
    agent.release()
    wait_until(lambda: running(client) == [])


def questions(client: TestClient, chat_id: str) -> list[str]:
    return [m["content"] for m in chat(client, chat_id)["messages"] if m["role"] == "user"]


def test_the_next_prompt_runs_when_the_answer_succeeds(client: TestClient, agent: TurnAgent) -> None:
    chat_id = held_turn(client, agent)
    added = add(client, chat_id, "two", caveman=True).json()
    assert added["started"] is False and [i["text"] for i in added["queue"]["items"]] == ["two"]

    agent.hold = False
    threading.Timer(0.3, agent.release).start()
    assert events(client, chat_id)[-1]["next"] is True
    wait_until(lambda: len(agent.asks) == 2 and running(client) == [])

    assert questions(client, chat_id) == ["one", "two"]
    assert agent.asks[1]["caveman"] is True
    assert queue(client, chat_id) == {"items": [], "paused": None}


def test_a_prompt_added_to_an_idle_chat_starts_at_once(client: TestClient, agent: TurnAgent) -> None:
    chat_id = new_id()
    start(client, chat_id, "one")
    wait_until(lambda: running(client) == [])

    added = add(client, chat_id, "two").json()

    assert added["started"] is True and added["chat"]["running"] is True
    wait_until(lambda: running(client) == [])
    assert questions(client, chat_id) == ["one", "two"]
    assert add(client, new_id(), "x").status_code == 404


@pytest.mark.parametrize("how", ["stopped", "failed"])
def test_a_stopped_or_failed_answer_pauses_until_resume(client: TestClient, agent: TurnAgent, how: str) -> None:
    chat_id = held_turn(client, agent)
    add(client, chat_id, "two")
    if how == "stopped":
        client.post(f"/turns/{chat_id}/cancel")
    else:
        agent.fail = "boom"
    finish(client, agent, chat_id)

    assert queue(client, chat_id)["paused"]["reason"] == how
    assert len(agent.asks) == 1

    agent.fail, agent.hold, agent.gate = None, True, None
    assert resume(client, chat_id).json()["started"] is True
    wait_until(lambda: agent.gate is not None)
    assert client.app.state.turns.get("u-1", chat_id).snapshot()["queued"] is True
    finish(client, agent, chat_id)
    assert questions(client, chat_id)[-1] == "two"
    assert queue(client, chat_id) == {"items": [], "paused": None}


def test_a_paused_queue_stays_paused_after_a_direct_prompt(client: TestClient, agent: TurnAgent) -> None:
    chat_id = held_turn(client, agent)
    add(client, chat_id, "two")
    client.post(f"/turns/{chat_id}/cancel")
    finish(client, agent, chat_id)

    start(client, chat_id, "direct")
    wait_until(lambda: running(client) == [])

    assert queue(client, chat_id)["paused"]["reason"] == "stopped"
    assert questions(client, chat_id) == ["one", "direct"]


def test_permissions_are_read_when_the_prompt_runs(client: TestClient, agent: TurnAgent, platform) -> None:
    chat_id = held_turn(client, agent)
    add(client, chat_id, "two")
    add(client, chat_id, "three")
    platform.forced = True
    agent.hold = False
    agent.release()
    wait_until(lambda: len(agent.asks) >= 2)
    assert agent.asks[1]["approval_mode"] == "ask"
    wait_until(lambda: running(client) == [])

    chat_id = held_turn(client, agent, "again")
    add(client, chat_id, "later")
    platform.granted["u-1"] = {"tools.execute"}
    finish(client, agent, chat_id)
    assert queue(client, chat_id)["paused"]["reason"] == "refused"


def test_a_usage_limit_pauses_the_queue(make_client, agent: TurnAgent) -> None:
    client = make_client(usage=UsageSettings(six_hour_token_limit=100))
    chat_id = held_turn(client, agent)
    add(client, chat_id, "two")
    finish(client, agent, chat_id)

    paused = queue(client, chat_id)["paused"]
    assert paused["reason"] == "limit" and "token limit" in paused["message"]
    assert questions(client, chat_id) == ["one"]


def test_a_queue_left_by_a_restart_reads_as_paused(client: TestClient, agent: TurnAgent, db_gateway) -> None:
    chat_id = new_id()
    start(client, chat_id, "one")
    wait_until(lambda: running(client) == [])
    db_gateway.records[("chat_queues", f"u-1:{chat_id}")] = {
        "key": f"u-1:{chat_id}", "owner": "u-1", "chat_id": chat_id, "paused": None, "holds_files": False,
        "items": [{"id": "0" * 16, "text": "two", "options": {}, "queued_at": "2026-11-28T00:00:00"}],
    }

    assert queue(client, chat_id)["paused"]["reason"] == "restart"
    assert len(agent.asks) == 1


def test_reorder_remove_limit_and_clear(client: TestClient, agent: TurnAgent, armory) -> None:
    chat_id = held_turn(client, agent)
    file_id = "f_" + "b" * 32
    for number in range(10):
        assert add(client, chat_id, f"p{number} {file_id if number == 0 else ''}").status_code == 200
    full = add(client, chat_id, "eleven")
    assert full.status_code == 409 and full.json()["detail"] == "The queue holds 10 prompts. Remove one first."
    wait_until(lambda: any(file_id.encode() in r.content for r in armory.requests))

    ids = [i["id"] for i in queue(client, chat_id)["items"]]
    ordered = client.put(f"/turns/{chat_id}/queue/order", json={"ids": ids[::-1]}).json()
    assert [i["id"] for i in ordered["items"]] == ids[::-1]
    assert client.put(f"/turns/{chat_id}/queue/order", json={"ids": ids[:2]}).status_code == 409
    assert client.delete(f"/turns/{chat_id}/queue/{ids[0]}").status_code == 200
    assert client.delete(f"/turns/{chat_id}/queue/{ids[0]}").status_code == 404
    assert client.delete(f"/turns/{chat_id}/queue").json() == {"items": [], "paused": None}
    finish(client, agent, chat_id)
    assert len(agent.asks) == 1


def test_clearing_the_chat_clears_the_queue(client: TestClient, agent: TurnAgent) -> None:
    chat_id = held_turn(client, agent)
    add(client, chat_id, "two")
    client.post(f"/turns/{chat_id}/cancel")
    finish(client, agent, chat_id)

    assert client.post(f"/turns/{chat_id}/clear").status_code == 200

    assert queue(client, chat_id) == {"items": [], "paused": None}
```

- [ ] **Step 2: Credentials from Portcullis**

In `apps/stronghold/src/platform.py`, add `from dataclasses import dataclass`, add after `PlatformError`:

```python
class AccountRefused(PlatformError):
    """The account is unknown or may not be used."""


@dataclass(frozen=True)
class Credentials:
    """A fresh requester token and what its account may do right now."""

    token: str
    forced_approval: bool
    tools_execute: bool
    chat: bool
```

Replace `requester_token` with:

```python
    async def credentials(self, uid: str) -> Credentials:
        """Portcullis issues these only while an answer of the account is running. A missing field reads as
        the safe side."""
        response = await self._send("POST", "/internal/requester-token", json={"uid": uid})
        if response.status_code in (403, 404):
            raise AccountRefused("Requester renewal refused")
        if response.status_code != 200:
            raise PlatformError("Requester renewal refused")
        try:
            body = response.json()
            token = body["token"]
            who = await verify_requester(self._keyring, token, "stronghold")
            if who.uid != uid:
                raise ValueError("requester mismatch")
        except (ValueError, KeyError, TypeError):
            raise PlatformError("Invalid requester renewal response") from None
        return Credentials(token, body.get("forced_approval") is not False,
                           body.get("tools_execute") is True, body.get("chat") is True)

    async def requester_token(self, uid: str) -> str:
        return (await self.credentials(uid)).token
```

- [ ] **Step 3: The engine's hook**

In `apps/stronghold/src/turns/engine.py`:

Add `from contextlib import nullcontext`, and add `Callable` and `AbstractAsyncContextManager` to the imports:

```python
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, nullcontext
```

In `Turn.snapshot`, add as the last entry of the returned dict:

```python
            **({"queued": True} if self.options.queued else {}),
```

At the end of `TurnRegistry.__init__`, add:

```python
        # Set after construction: what happens as a turn ends (the prompt queue). Entered while the turn
        # still counts as running; yields a function that starts the next turn, or None.
        self.follow_up: Callable[[Turn, str], AbstractAsyncContextManager[Callable[[], object] | None]] | None = None
        self._closing = False
```

Make `self._closing = True` the first line of `shutdown`.

In `_publish`, replace `turn.events.append({**event, "sequence": turn.sequence})` with:

```python
            queued = {"queued": True} if turn.options.queued else {}
            turn.events.append({**event, **queued, "sequence": turn.sequence})
```

In `_finish`, replace the line `await self._publish(turn, terminal, status)` with:

```python
        outcome = "restart" if self._closing else status
        following = self.follow_up(turn, outcome) if self.follow_up is not None else nullcontext(None)
        async with following as launch:
            if launch is not None:
                terminal["next"] = True
            await self._publish(turn, terminal, status)
            if launch is not None:
                try:
                    launch()  # no await since the turn stopped running: its slot is still free
                except Exception:
                    logger.exception("starting the prompt after turn %s failed", turn.request_id)
```

- [ ] **Step 4: The queue service**

`apps/stronghold/src/turns/prompt_queue.py`:

```python
"""The prompts a chat runs after its current answer.

A queue moves only when an answer succeeds, or on Resume. Anything else pauses it. Each change of one chat's
queue happens under that chat's lock; `after` keeps the lock until the ended turn has published, so a prompt
added at that moment either runs next or starts on its own."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from src.chats.queue_store import ChatQueueStore, ItemGone, OrderMismatch, Queue, public
from src.chats.store import ChatStore
from src.platform import AccountRefused, PlatformError
from src.requester import Requester
from src.turns.engine import Turn, TurnRegistry
from src.turns.requests import Trusted, TurnRequest
from src.turns.starter import TOO_MANY, TurnRefused, TurnStarter

logger = logging.getLogger(__name__)

PAUSES = {
    "stopped": "Stopped. Resume to run the next prompt.",
    "failed": "The last answer failed. Resume to run the next prompt.",
    "restart": "Stronghold restarted. Resume to run the next prompt.",
    "refused": "Your account may no longer chat.",
    "unavailable": "A service could not be reached. Resume to try again.",
}
_OUTCOMES = {"cancelled": "stopped", "failed": "failed", "restart": "restart"}

Launch = Callable[[], Turn]


def _started(state: Queue, chat: dict[str, Any], turn: Turn) -> dict[str, Any]:
    details = {k: v for k, v in chat.items() if k != "messages"}
    return {"queue": public(state), "started": True, "chat": {**details, "running": True}, "sequence": turn.sequence}


class PromptQueue:
    def __init__(self, store: ChatQueueStore, chats: ChatStore, turns: TurnRegistry, starter: TurnStarter,
                 platform: Any) -> None:
        self._store, self._chats, self._turns = store, chats, turns
        self._starter, self._platform = starter, platform

    # --- the user's actions ----------------------------------------------------------------

    async def view(self, owner: str, chat_id: str) -> Queue:
        async with self._store.lock(owner, chat_id):
            return public(await self._current(owner, chat_id))

    async def add(self, who: Requester, chat_id: str, text: str, options: dict[str, Any], trusted: Trusted) -> dict[str, Any]:
        async with self._store.lock(who.uid, chat_id):
            await self._chats.get(who.uid, chat_id)  # a queue belongs to an existing chat
            state = await self._current(who.uid, chat_id)
            if not state["items"] and not self._turns.is_running(who.uid, chat_id):
                body = TurnRequest(question=text, trusted=trusted, **options)
                prepared = await self._starter.prepare(who, chat_id, body)
                return _started(state, prepared.chat, self._starter.launch(who, chat_id, prepared))
            state = self._store.added(state, text, options)
            await self._store.write(who.uid, chat_id, state)
        await self._chats.hold_files(who.uid, chat_id)
        return {"queue": public(state), "started": False}

    async def reorder(self, owner: str, chat_id: str, ids: list[str]) -> Queue:
        async with self._store.lock(owner, chat_id):
            state = await self._current(owner, chat_id)
            items = {item["id"]: item for item in state["items"]}
            if sorted(ids) != sorted(items):
                raise OrderMismatch
            state = {**state, "items": [items[i] for i in ids]}
            await self._store.write(owner, chat_id, state)
            return public(state)

    async def remove(self, owner: str, chat_id: str, item_id: str) -> Queue:
        async with self._store.lock(owner, chat_id):
            state = await self._current(owner, chat_id)
            left = [item for item in state["items"] if item["id"] != item_id]
            if len(left) == len(state["items"]):
                raise ItemGone
            await self._store.write(owner, chat_id, {**state, "items": left})
            return public(await self._store.read(owner, chat_id))

    async def clear(self, owner: str, chat_id: str) -> Queue:
        async with self._store.lock(owner, chat_id):
            state = await self._store.read(owner, chat_id)
            await self._store.write(owner, chat_id, {**state, "items": []})
            return public({**state, "items": [], "paused": None})

    async def resume(self, who: Requester, chat_id: str, trusted: Trusted) -> dict[str, Any]:
        async with self._store.lock(who.uid, chat_id):
            state = await self._store.read(who.uid, chat_id)
            running = self._turns.is_running(who.uid, chat_id)
            if state["items"] and not running and len(self._turns.running_chat_ids(who.uid)) >= self._turns.max_running:
                raise TurnRefused("busy", 429, TOO_MANY)
            if state["items"]:
                state = {**state, "paused": None}
                await self._store.write(who.uid, chat_id, state)
            if running or not state["items"]:
                return {"queue": public(state), "started": False}
            try:
                prepared, launch = await self._next(who, chat_id, state, trusted, "")
                turn = launch()
            except TurnRefused as error:
                await self._pause(who.uid, chat_id, error.reason, error.detail)
                raise
            return _started(await self._store.read(who.uid, chat_id), prepared.chat, turn)

    # --- as a turn ends ----------------------------------------------------------------------

    @asynccontextmanager
    async def after(self, turn: Turn, outcome: str) -> AsyncIterator[Callable[[], object] | None]:
        """The turn registry's follow-up. Never raises: the ended turn must still be published."""
        async with self._store.lock(turn.owner, turn.chat_id):
            try:
                launch = await self._follow(turn, outcome)
            except Exception:
                logger.exception("the prompt queue could not continue after turn %s", turn.request_id)
                launch = None
                await self._pause_quietly(turn.owner, turn.chat_id, "unavailable")
            yield launch

    async def _follow(self, turn: Turn, outcome: str) -> Launch | None:
        owner, chat_id = turn.owner, turn.chat_id
        state = await self._store.read(owner, chat_id)
        if not state["items"]:
            return None
        if outcome != "completed":
            await self._pause(owner, chat_id, _OUTCOMES.get(outcome, "failed"))
            return None
        if state["paused"]:
            return None
        try:
            credentials = await self._platform.credentials(owner)
        except AccountRefused:
            await self._pause(owner, chat_id, "refused")
            return None
        except PlatformError:
            await self._pause(owner, chat_id, "unavailable")
            return None
        if not credentials.chat:
            await self._pause(owner, chat_id, "refused")
            return None
        who = Requester(uid=owner, username=turn.caller.username, email=turn.caller.email)
        trusted = Trusted(forced_approval=credentials.forced_approval, tools_execute=credentials.tools_execute)
        try:
            _, launch = await self._next(who, chat_id, state, trusted, credentials.token)
        except TurnRefused as error:
            await self._pause(owner, chat_id, error.reason, error.detail)
            return None
        return launch

    async def _next(self, who: Requester, chat_id: str, state: Queue, trusted: Trusted, token: str):
        """Prepares the first queued prompt; it leaves the queue once the chat saved it."""
        item = state["items"][0]
        body = TurnRequest(question=item["text"], trusted=trusted, **item["options"])

        async def taken() -> None:
            await self._store.write(who.uid, chat_id, {**state, "items": state["items"][1:]})

        prepared = await self._starter.prepare(who, chat_id, body, queued=True, on_saved=taken)
        return prepared, lambda: self._starter.launch(who, chat_id, prepared, token)

    # --- pausing -----------------------------------------------------------------------------

    async def _current(self, owner: str, chat_id: str) -> Queue:
        """The queue as it stands. Prompts with no pause and no running answer were left by a restart."""
        state = await self._store.read(owner, chat_id)
        if state["items"] and state["paused"] is None and not self._turns.is_running(owner, chat_id):
            await self._pause(owner, chat_id, "restart")
            state = await self._store.read(owner, chat_id)
        return state

    async def _pause(self, owner: str, chat_id: str, reason: str, message: str | None = None) -> None:
        state = await self._store.read(owner, chat_id)
        if state["items"]:
            paused = {"reason": reason, "message": str(message or PAUSES.get(reason, PAUSES["failed"]))}
            await self._store.write(owner, chat_id, {**state, "paused": paused})

    async def _pause_quietly(self, owner: str, chat_id: str, reason: str) -> None:
        try:
            await self._pause(owner, chat_id, reason)
        except Exception:  # storage is down: the next read finds no running answer and pauses it
            logger.exception("a prompt queue could not be paused")
```

In `engine.py`, add after `running_chat_ids`:

```python
    @property
    def max_running(self) -> int:
        return self._max_running
```

- [ ] **Step 5: Routes and wiring**

`apps/stronghold/src/turns/queue_routes.py`:

```python
"""/turns/{chat_id}/queue: the prompts waiting behind a chat's answer. Portcullis passes these on as
/api/chats/{id}/queue and adds the `trusted` block where a turn may start."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, Field

from src.chats.queue_store import MAX_ITEMS, ItemGone, OrderMismatch, QueueFull, QueueTooLarge
from src.chats.store import ChatNotFound
from src.requester import Requester, current_requester
from src.turns.prompt_queue import PromptQueue
from src.turns.requests import QUESTION_MAX, Trusted, TurnOptionsIn
from src.turns.routes import ChatId, get_queue

router = APIRouter(prefix="/turns", tags=["queue"])
ItemId = Path(pattern=r"^[0-9a-f]{16}$")

_REFUSALS: dict[type[Exception], tuple[int, str]] = {
    ChatNotFound: (status.HTTP_404_NOT_FOUND, "Chat not found"),
    ItemGone: (status.HTTP_404_NOT_FOUND, "That prompt already started or was removed."),
    OrderMismatch: (status.HTTP_409_CONFLICT, "The queue changed. Try again."),
    QueueFull: (status.HTTP_409_CONFLICT, f"The queue holds {MAX_ITEMS} prompts. Remove one first."),
    QueueTooLarge: (status.HTTP_413_CONTENT_TOO_LARGE, "The queued prompts are larger than 2 MB."),
}


class QueueAdd(TurnOptionsIn):
    question: str = Field(min_length=1, max_length=QUESTION_MAX)
    trusted: Trusted = Field(default_factory=Trusted)


class QueueOrder(BaseModel):
    ids: list[str] = Field(max_length=MAX_ITEMS)


class QueueResume(BaseModel):
    trusted: Trusted = Field(default_factory=Trusted)


async def _answer(action: Awaitable[dict[str, Any]]) -> dict[str, Any]:
    try:
        return await action
    except tuple(_REFUSALS) as error:
        code, detail = _REFUSALS[type(error)]
        raise HTTPException(code, detail) from error


@router.get("/{chat_id}/queue")
async def view_queue(chat_id: str = ChatId, who: Requester = Depends(current_requester),
                     queue: PromptQueue = Depends(get_queue)) -> dict:
    return await _answer(queue.view(who.uid, chat_id))


@router.post("/{chat_id}/queue")
async def add_prompt(body: QueueAdd, chat_id: str = ChatId, who: Requester = Depends(current_requester),
                     queue: PromptQueue = Depends(get_queue)) -> dict:
    options = body.model_dump(include=set(TurnOptionsIn.model_fields))
    return await _answer(queue.add(who, chat_id, body.question, options, body.trusted))


@router.put("/{chat_id}/queue/order")
async def reorder_queue(body: QueueOrder, chat_id: str = ChatId, who: Requester = Depends(current_requester),
                        queue: PromptQueue = Depends(get_queue)) -> dict:
    return await _answer(queue.reorder(who.uid, chat_id, body.ids))


@router.delete("/{chat_id}/queue/{item_id}")
async def remove_prompt(chat_id: str = ChatId, item_id: str = ItemId, who: Requester = Depends(current_requester),
                        queue: PromptQueue = Depends(get_queue)) -> dict:
    return await _answer(queue.remove(who.uid, chat_id, item_id))


@router.delete("/{chat_id}/queue")
async def clear_queue(chat_id: str = ChatId, who: Requester = Depends(current_requester),
                      queue: PromptQueue = Depends(get_queue)) -> dict:
    return await _answer(queue.clear(who.uid, chat_id))


@router.post("/{chat_id}/queue/resume")
async def resume_queue(body: QueueResume, chat_id: str = ChatId, who: Requester = Depends(current_requester),
                       queue: PromptQueue = Depends(get_queue)) -> dict:
    return await _answer(queue.resume(who, chat_id, body.trusted))
```

In `apps/stronghold/src/turns/routes.py`:

Add `from src.turns.prompt_queue import PromptQueue`, add after `get_starter`:

```python
def get_queue(request: Request) -> PromptQueue:
    return request.app.state.prompt_queue
```

In `clear_chat`, add the parameter `queue: PromptQueue = Depends(get_queue)` and, just before `return _out(chat, pricing)`:

```python
    await queue.clear(who.uid, chat_id)
```

In `apps/stronghold/src/api.py`:

Add the imports:

```python
from src.chats.queue_store import ChatQueueStore
from src.turns import queue_routes
from src.turns.prompt_queue import PromptQueue
```

Replace the `app.state.chats = ...` line:

```python
        app.state.queues = ChatQueueStore(app.state.store)
        app.state.chats = ChatStore(app.state.store, app.state.shares, app.state.file_holds, app.state.queues)
```

Add after the `app.state.starter = TurnStarter(...)` statement:

```python
        app.state.prompt_queue = PromptQueue(
            app.state.queues, app.state.chats, app.state.turns, app.state.starter, app.state.platform)
        app.state.turns.follow_up = app.state.prompt_queue.after
```

Add after `app.include_router(turns_routes.router)`:

```python
    app.include_router(queue_routes.router)
```

- [ ] **Step 6: Run the tests**

Run: `cd apps/stronghold && UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q -p no:warnings tests/test_prompt_queue.py tests/test_turns.py tests/test_turn_approvals.py tests/test_requester_renewal.py tests/test_keys_and_platform.py`
Expected: PASS.

---

### Task 4: Portcullis

**Files:**
- Modify: `apps/portcullis/src/routes/internal.py`, `apps/portcullis/src/routes/chats.py`, `apps/portcullis/tests/fake_turns.py`
- Test: `apps/portcullis/tests/test_prompt_queue.py` (new)

**Interfaces:**
- Consumes: Stronghold's `/turns/{chat_id}/queue` routes and answer shapes (Task 3).
- Produces: `/api/chats/{chat_id}/queue` routes; `POST /internal/requester-token` answers `{"token", "forced_approval", "tools_execute", "chat"}`.

- [ ] **Step 1: Write the failing test**

In `apps/portcullis/tests/fake_turns.py`, add to the `FakeTurns` fields:

```python
    queue_answer: dict[str, Any] = field(default_factory=lambda: {"items": [], "paused": None})
```

and in `respond`, directly after the `if self.refuse:` block:

```python
        if "/queue" in path:
            return httpx.Response(200, json=self.queue_answer)
```

`apps/portcullis/tests/test_prompt_queue.py`:

```python
"""/api/chats/{id}/queue goes to Stronghold with Portcullis's `trusted` block, and a running turn's token
answer says what the account may do now."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import FakeEmailSender
from tests.fake_turns import chat_doc
from tests.test_admin import login, make_member
from tests.test_internal_api import internal_headers, uid_of
from tests.test_registration import as_admin
from tests.turn_helpers import new_id

TRUSTED = {"forced_approval": False, "tools_execute": True}


def test_queue_routes_reach_stronghold_with_the_trusted_block(client: TestClient, upstream) -> None:
    as_admin(client)
    chat_id = new_id()
    url = f"/api/chats/{chat_id}/queue"
    upstream.turns.queue_answer = {"queue": {"items": [], "paused": None}, "started": False}

    assert client.post(url, json={"question": "next", "title": "x", "trusted": {"forced_approval": False}}).status_code == 200
    assert client.post(f"{url}/resume").status_code == 200
    assert client.put(f"{url}/order", json={"ids": ["0" * 16]}).status_code == 200
    assert client.delete(f"{url}/{'0' * 16}").status_code == 200
    assert client.delete(url).status_code == 200
    assert client.get(url).status_code == 200

    added = upstream.turns.bodies("POST", "/queue")[-1]
    assert added["trusted"] == TRUSTED and added["question"] == "next" and "title" not in added
    assert upstream.turns.bodies("POST", "/resume")[-1] == {"trusted": TRUSTED}
    assert [(m, p.removeprefix(f"/turns/{chat_id}")) for m, p, _ in upstream.turns.calls] == [
        ("POST", "/queue"), ("POST", "/queue/resume"), ("PUT", "/queue/order"),
        ("DELETE", f"/queue/{'0' * 16}"), ("DELETE", "/queue"), ("GET", "/queue")]


def test_a_started_prompt_comes_back_in_the_browsers_shape(client: TestClient, upstream) -> None:
    as_admin(client)
    chat_id = new_id()
    upstream.turns.queue_answer = {
        "queue": {"items": [], "paused": None}, "started": True, "chat": chat_doc(chat_id), "sequence": 7}

    body = client.post(f"/api/chats/{chat_id}/queue", json={"question": "now"}).json()

    assert (body["chat"]["id"], body["chat"]["running"], body["sequence"]) == (chat_id, True, 7)


def test_the_queue_needs_chat_use(client: TestClient, email: FakeEmailSender, upstream) -> None:
    url = f"/api/chats/{new_id()}/queue"
    assert client.get(url).status_code == 401
    make_member(client, email, verify=False)
    login(client, "alice")
    assert client.post(url, json={"question": "x"}).status_code == 403
    assert upstream.turns.calls == []


def test_a_running_turns_token_says_what_the_account_may_do(client: TestClient, upstream) -> None:
    uid = uid_of(client, "root")
    ask = lambda: client.post("/internal/requester-token", json={"uid": uid}, headers=internal_headers(client))
    assert ask().status_code == 409  # no answer is running

    upstream.turns.running = {new_id()}
    body = ask().json()

    assert body["token"] and body["chat"] is True and body["tools_execute"] is True
    assert body["forced_approval"] is False
```

- [ ] **Step 2: The token answer**

In `apps/portcullis/src/routes/internal.py`:

Add the imports:

```python
from src.deps import get_db_session, get_log_writer, get_settings_service
from src.routes.server_info import get_server_info
from src.services.mcp_server_info import McpServerInfo
from src.services.permissions import CHAT_USE, TOOLS_EXECUTE
from src.services.settings_service import SettingsService
from src.services.tool_approval import forced_approval
```

(the first line replaces the existing `from src.deps import ...` line).

Replace `renew_requester`:

```python
@router.post("/requester-token")
async def renew_requester(
    body: RequesterTokenIn, request: Request, session: AsyncSession = Depends(get_db_session),
    info: McpServerInfo = Depends(get_server_info), app_settings: SettingsService = Depends(get_settings_service),
) -> dict[str, str | bool]:
    """Renew only active accounts with an existing running Stronghold turn. The permissions are the
    account's current ones: Stronghold starts a queued prompt with them."""
    account = await _usable_account(session, body.uid)
    response = await request.app.state.stronghold.forward("GET", "/turns/running", account)
    import json
    try:
        running = json.loads(response.body)
    except (ValueError, TypeError):
        running = None
    if response.status != 200 or not isinstance(running, dict) or not running.get("chat_ids"):
        raise HTTPException(status.HTTP_409_CONFLICT, "No running turn")
    headers = identity_headers(account.username, account.email, account.uid, fresh=True,
                               identity=request.app.state.keyring)
    return {
        "token": headers["X-Citadel-Requester"],
        "forced_approval": await forced_approval(info, app_settings, account),
        "tools_execute": TOOLS_EXECUTE in account.permission_names,
        "chat": CHAT_USE in account.permission_names,
    }
```

- [ ] **Step 3: The queue routes**

In `apps/portcullis/src/routes/chats.py`, add after `class ElicitationRequest` and the other request models:

```python
class QueueOrderRequest(BaseModel):
    ids: list[str] = Field(max_length=10)
```

Add next to `ChatId`:

```python
QueueItemId = Path(pattern=r"^[0-9a-f]{16}$")
```

Add before the `# --- summarize / clear` comment:

```python
# --- the prompt queue: Stronghold keeps and runs it -------------------------------------------


async def _trusted(info: McpServerInfo, app_settings: SettingsService, account: Account) -> dict[str, bool]:
    return {
        "forced_approval": await forced_approval(info, app_settings, account),
        "tools_execute": TOOLS_EXECUTE in account.permission_names,
    }


def _queue_out(answer: ForwardedResponse) -> Response:
    """Stronghold's answer; a chat in it (a prompt started at once) takes the browser's shape."""
    if answer.status != status.HTTP_200_OK:
        return as_response(answer)
    body = json.loads(answer.body)
    if body.get("chat"):
        body["chat"] = ChatSummaryOut.of(ChatRecord.of(body["chat"]), running=True).model_dump(mode="json")
    return Response(json.dumps(body), media_type="application/json")


@router.get("/{chat_id}/queue")
async def view_queue(chat_id: str = ChatId, account: Account = Depends(require_chat),
                     stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return _queue_out(await stronghold.forward("GET", f"/turns/{chat_id}/queue", account))


@router.post("/{chat_id}/queue")
async def add_to_queue(
    body: TurnRequest, chat_id: str = ChatId, account: Account = Depends(require_chat),
    stronghold: StrongholdForwarder = Depends(get_stronghold), info: McpServerInfo = Depends(get_server_info),
    app_settings: SettingsService = Depends(get_settings_service),
) -> Response:
    """Queues a prompt behind the running answer; with nothing running it starts at once."""
    payload = {**body.model_dump(exclude={"agent_id", "title", "truncate_to"}),
               "trusted": await _trusted(info, app_settings, account)}
    return _queue_out(await stronghold.forward("POST", f"/turns/{chat_id}/queue", account, json=payload))


@router.post("/{chat_id}/queue/resume")
async def resume_queue(
    chat_id: str = ChatId, account: Account = Depends(require_chat),
    stronghold: StrongholdForwarder = Depends(get_stronghold), info: McpServerInfo = Depends(get_server_info),
    app_settings: SettingsService = Depends(get_settings_service),
) -> Response:
    payload = {"trusted": await _trusted(info, app_settings, account)}
    return _queue_out(await stronghold.forward("POST", f"/turns/{chat_id}/queue/resume", account, json=payload))


@router.put("/{chat_id}/queue/order")
async def reorder_queue(body: QueueOrderRequest, chat_id: str = ChatId, account: Account = Depends(require_chat),
                        stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return _queue_out(await stronghold.forward(
        "PUT", f"/turns/{chat_id}/queue/order", account, json=body.model_dump()))


@router.delete("/{chat_id}/queue/{item_id}")
async def remove_queued(chat_id: str = ChatId, item_id: str = QueueItemId, account: Account = Depends(require_chat),
                        stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return _queue_out(await stronghold.forward("DELETE", f"/turns/{chat_id}/queue/{item_id}", account))


@router.delete("/{chat_id}/queue")
async def clear_queue(chat_id: str = ChatId, account: Account = Depends(require_chat),
                      stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return _queue_out(await stronghold.forward("DELETE", f"/turns/{chat_id}/queue", account))
```

- [ ] **Step 4: Run the tests**

Run: `cd apps/portcullis && UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q -p no:warnings tests/test_prompt_queue.py tests/test_turn_passthrough.py tests/test_internal_api.py tests/test_service_auth.py`
Expected: PASS.

---

### Task 5: Documents and commit

**Files:**
- Modify: `apps/stronghold/README.md`, `apps/portcullis/README.md`, `docs/superpowers/specs/2026-11-28-prompt-queue-design.md`

- [ ] **Step 1: Stronghold README**

Add below the `/turns/...` row of the routes table:

```markdown
| `/turns/{chat}/queue` | The chat's prompt queue (`chat_queues`): `GET`, `POST` (add), `PUT .../order`, `DELETE .../{item}`, `DELETE` (clear), `POST .../resume`. When an answer succeeds the first queued prompt starts, with permissions read from Portcullis at that moment. A stopped or failed answer, a restart, a usage limit or a refused account pauses the queue. At most 10 prompts and 2 MB per chat |
```

- [ ] **Step 2: Portcullis README**

Add below the `GET /api/chats/{id}/events?after=N` row of the API table:

```markdown
| `GET`/`POST`/`DELETE` | `/api/chats/{id}/queue` | `chat.use` | The chat's prompt queue, kept and run by Stronghold; also `PUT .../order`, `DELETE .../{item}` and `POST .../resume`. Portcullis adds the `trusted` block. `POST /internal/requester-token` returns the account's current forced approval, tool access and chat access with the token |
```

- [ ] **Step 3: Spec**

Replace the line `- At startup every non-empty queue that is not paused is paused with `restart`.` with:

```markdown
- After a restart a non-empty queue with no pause and no running answer is paused with `restart` when it is next read.
```

- [ ] **Step 4: Commit**

```bash
git add apps/stronghold apps/portcullis docs/superpowers
git commit -m "feat(queue): Stronghold keeps and runs a prompt queue per chat"
```
