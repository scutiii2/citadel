# Keep chat files, Part 1: holds Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task, in one
> session. Steps use checkbox (`- [ ]`) syntax for tracking. No subagent review, no commit per task.

**Goal:** A file a chat mentions stays in Armory until the last chat holding it is removed.

**Architecture:** Both Armory file stores gain per-file holds (a list of chat ids in the sidecar). Stronghold finds the
file ids in every saved transcript and puts hold and release calls in a Treasury collection, which one background task
sends to two new Armory routes.

**Tech Stack:** Python, Starlette (Armory), FastAPI and httpx (Stronghold), pytest with `asyncio_mode = "auto"`.

**Spec:** `docs/superpowers/specs/2026-11-27-keep-chat-files-design.md` (sections "Rules" and "Part 1").

## Global Constraints

- A held file never expires. Releasing a file's last hold deletes it. A file no chat holds expires as before.
- Holds are only added while a chat exists; edit, retry, clear and compaction remove none.
- An account holds only its own files; unknown, expired and foreign ids are ignored.
- Held files count toward the account cap. Full message, in both stores:
  `Your files would use more than N MB. Delete old chats or files to free space.`
- Results of `tool_files_list`, `tool_pdf_listFiles`, `tool_media_listFiles` and `tool_media_packages` take no hold.
- `POST /holds` takes at most 500 ids. Only the Stronghold service may call `/holds` and `/holds/release`.
- Saving or deleting a chat never waits for Armory and never fails because of it.
- Tests run per task only: `cd apps/<service> && UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q <files>`.

Two points differ from the spec's wording; Task 5 updates the spec:

- A release is queued only for a chat that has queued a hold (the chat document records `holds_files`), so removing a
  chat without files sends nothing.
- The id finder is a function, not a class.

## Files

| File (under `apps/` unless it starts with `libs/`) | Responsibility |
|---|---|
| `armory/src/services/session_file_store.py` | holds: live check, view, hold, release, full message |
| `armory/src/services/user_files/store.py`, `armory/src/capabilities/media_downloader/utils/store/file_store.py` | `holders` field, full message |
| `armory/src/capabilities/media_downloader/utils/service.py` | full message before a download |
| `armory/src/capabilities/{files,pdf_merger}/...`, `.../media_downloader/utils/models.py` | `kept` in replies |
| `armory/src/services/chat_holds.py` (new) | one call across both stores |
| `armory/src/holds_routes.py` (new), `armory/src/run.py` | the two routes |
| `libs/citadel_auth/citadel_auth/policy.py` and its 5 copies | Stronghold may call `/holds` |
| `stronghold/src/chats/file_refs.py` (new) | file ids in messages |
| `stronghold/src/chats/file_holds.py` (new) | the queue |
| `stronghold/src/chats/armory_holds.py` (new) | signed calls to Armory |
| `stronghold/src/chats/hold_sender.py` (new) | the background sender |
| `stronghold/src/chats/store.py`, `schema/models.py`, `schema/catalog.py`, `api.py` | wiring |

---

### Task 1: Holds in the file stores

**Files:** Modify `armory/src/services/session_file_store.py`, `services/user_files/store.py`,
`capabilities/media_downloader/utils/store/file_store.py`, `capabilities/media_downloader/utils/service.py`,
`capabilities/media_downloader/utils/models.py`, `capabilities/pdf_merger/utils/models.py`,
`capabilities/files/contract.py`, `capabilities/files/domain.py`. Create `armory/tests/test_chat_holds.py`.

**Interfaces — Produces:** `SessionFileStore.hold(session, chat_id, file_ids) -> list[str]`,
`SessionFileStore.release(session, chat_ids | None) -> int`, `FULL_MESSAGE` (format key `mb`), field
`holders: tuple[str, ...]` on both `StoredFile` classes, `kept: bool` on the three reply models.

- [ ] **Step 1: Write the failing tests** in `tests/test_chat_holds.py`:

```python
"""Chat holds: a held file lives until the last chat holding it is removed."""
import json

import pytest

from src.capabilities.media_downloader.utils.store.file_store import FileStore as MediaStore
from src.capabilities.pdf_merger.utils.models import FileInfo
from src.services.file_errors import FileError
from src.services.user_files.store import FileStore

UNKNOWN = "f_" + "0" * 32


def user_store(root, now, max_session=2000):
    return FileStore(root, ttl_seconds=100, max_file_bytes=1000, max_session_bytes=max_session, clock=lambda: now[0])


async def add(store, session="u1", data=b"hello"):
    async def chunks():
        yield data

    pending = await store.write_stream(session, chunks())
    return await store.commit(pending, name="a.txt", mime="text/plain", kind="text", pages=0)


async def test_a_held_file_outlives_its_lifetime_until_the_last_chat_lets_go(tmp_path):
    now = [1000.0]
    store = user_store(tmp_path, now)
    stored = await add(store)
    assert await store.hold("u1", "chat-a", [stored.file_id, UNKNOWN]) == [stored.file_id]
    await store.hold("u1", "chat-b", [stored.file_id])
    now[0] = 10_000.0

    assert await store.sweep() == 0
    seen = store.get(stored.file_id, "u1")
    assert seen.expires_at == 10_100.0 and FileInfo.of(seen).kept
    assert [f.file_id for f in store.list("u1")] == [stored.file_id] and store.session_usage("u1") == 5

    assert await store.release("u1", ["chat-a"]) == 0
    assert await store.release("u1", ["chat-b"]) == 1
    assert store.list("u1") == [] and not store.path(stored).exists()
    assert await store.release("u1", ["chat-b"]) == 0


async def test_only_the_owner_holds_or_releases_and_only_a_live_file(tmp_path):
    now = [1000.0]
    store = user_store(tmp_path, now)
    mine, free = await add(store), await add(store)

    assert await store.hold("u2", "chat-a", [mine.file_id]) == []
    await store.hold("u1", "chat-a", [mine.file_id])
    assert await store.release("u2", None) == 0
    now[0] = 10_000.0
    assert await store.hold("u1", "chat-a", [free.file_id]) == []  # already expired
    assert await store.sweep() == 1
    assert await store.release("u1", None) == 1


async def test_holds_survive_a_restart_and_old_sidecars_still_load(tmp_path):
    now = [1000.0]
    store = user_store(tmp_path, now)
    held, old = await add(store), await add(store)
    await store.hold("u1", "chat-a", [held.file_id])
    meta = store._meta_path(old)
    before_holds = json.loads(meta.read_text("utf-8"))
    del before_holds["holders"]
    meta.write_text(json.dumps(before_holds), "utf-8")

    fresh = user_store(tmp_path, now)
    assert await fresh.load_index() == 2
    now[0] = 10_000.0
    assert [f.file_id for f in fresh.list("u1")] == [held.file_id]


async def test_a_held_file_still_counts_toward_the_cap(tmp_path):
    now = [1000.0]
    store = user_store(tmp_path, now, max_session=8)
    stored = await add(store)
    await store.hold("u1", "chat-a", [stored.file_id])
    now[0] = 10_000.0

    with pytest.raises(FileError) as error:
        await add(store)

    assert "Delete old chats or files" in error.value.message


async def test_media_downloads_are_held_the_same_way(tmp_path):
    now = [1000.0]
    store = MediaStore(tmp_path, ttl_seconds=100, max_file_bytes=1000, max_session_bytes=2000, clock=lambda: now[0])
    source = await store.make_work_dir() / "v.mp4"
    source.write_bytes(b"x" * 10)
    stored = await store.commit_file("uid:u1", source, name="v.mp4", mime="video/mp4", kind="video", duration=None)
    await store.hold("uid:u1", "chat-a", [stored.file_id])
    now[0] = 10_000.0

    assert await store.sweep() == 0 and store.get(stored.file_id, "uid:u1").holders == ("chat-a",)
    assert await store.release("uid:u1", ["chat-a"]) == 1
```

- [ ] **Step 2:** Run `pytest -q tests/test_chat_holds.py` in `apps/armory`. Expected: FAIL (`hold` does not exist).
- [ ] **Step 3: Implement the base store.** In `services/session_file_store.py`:

Imports: add `import os`; change the collections line to `from collections.abc import Callable, Collection`; add
`from dataclasses import asdict, replace`.

After `DATA_NAME_RE = ...`:

```python
# Said by every store when an account's cap would be passed.
FULL_MESSAGE = "Your files would use more than {mb} MB. Delete old chats or files to free space."
```

At the end of `__init__`:

```python
        # Holds and hand deletion rewrite or remove the same sidecar.
        self._holding = asyncio.Lock()
```

Replace `get`, `list` and `session_usage` with:

```python
    def _live(self, file: Any) -> bool:
        """A file a chat holds never expires."""
        return bool(file.holders) or file.expires_at > self._clock()

    def _view(self, file: Any) -> Any:
        """What callers see: a held file always shows a full lifetime ahead, so a reader that hides expired files
        keeps showing it."""
        return replace(file, expires_at=self._clock() + self._ttl) if file.holders else file

    def get(self, file_id: str, session: str | None) -> Any:
        """The file, if it is live and ``session`` may see it (None = any)."""
        file = self._index.get(file_id)
        if not self._valid_id(file_id) or file is None or not self._live(file) or (session is not None and file.session != session):
            raise self._not_found(file_id)
        return self._view(file)

    def list(self, session: str) -> list[Any]:
        files = [self._view(f) for f in self._index.values() if f.session == session and self._live(f)]
        return sorted(files, key=lambda f: f.created_at)

    def session_usage(self, session: str) -> int:
        return sum(f.size for f in self.list(session))

    # --- chat holds --------------------------------------------------------

    async def hold(self, session: str, chat_id: str, file_ids: Collection[str]) -> list[str]:
        """`chat_id` keeps those of `session`'s live files; other ids are ignored. Returns the ids held."""
        held = []
        async with self._holding:
            for file_id in file_ids:
                file = self._index.get(file_id)
                if file is None or file.session != session or not self._live(file):
                    continue
                if chat_id not in file.holders:
                    await self._save_holders(file, {*file.holders, chat_id})
                held.append(file_id)
        return held

    async def release(self, session: str, chat_ids: Collection[str] | None) -> int:
        """Drops the holds of `chat_ids` (None: of every chat) and deletes the files no chat holds any more.
        Returns how many were deleted. Safe to repeat."""
        removed = 0
        async with self._holding:
            for file in [f for f in self._index.values() if f.session == session and f.holders]:
                kept = set() if chat_ids is None else set(file.holders) - set(chat_ids)
                if len(kept) == len(file.holders):
                    continue
                if kept:
                    await self._save_holders(file, kept)
                elif await self._remove(file):
                    removed += 1
                else:
                    raise self._delete_failed()
        return removed

    async def _save_holders(self, file: Any, chat_ids: set[str]) -> None:
        updated = replace(file, holders=tuple(sorted(chat_ids)))
        meta = self._meta_path(file)

        def write() -> None:
            part = meta.with_name(meta.name + ".part")
            part.write_text(json.dumps(asdict(updated)), "utf-8")
            os.replace(part, meta)

        await asyncio.to_thread(write)
        self._index[file.file_id] = updated
```

Replace `delete` and the body of `sweep`:

```python
    async def delete(self, file_id: str, session: str | None) -> None:
        async with self._holding:
            if not await self._remove(self.get(file_id, session)):
                raise self._delete_failed()

    async def sweep(self) -> int:
        """Delete every expired file no chat holds. Returns how many were removed."""
        removed = 0
        for file in [f for f in self._index.values() if not self._live(f)]:
            if await self._remove(file):
                removed += 1
        return removed
```

- [ ] **Step 4: Both stores.** Add as the last field of both `StoredFile` dataclasses:

```python
    holders: tuple[str, ...] = ()  # the chats that keep this file
```

In `user_files/store.py` and `media_downloader/utils/store/file_store.py` import `FULL_MESSAGE` from
`src.services.session_file_store` and replace the quota text
`f"Your files would use more than {self._max_session_bytes // MB} MB. Delete some files or wait for them to expire."`
with `FULL_MESSAGE.format(mb=self._max_session_bytes // MB)`.

In `media_downloader/utils/service.py` import `FULL_MESSAGE` from the same module and in `_enforce_caps` replace the
last `raise DownloaderError(...)` with:

```python
            raise DownloaderError(
                ErrorCode.LIMIT_EXCEEDED, FULL_MESSAGE.format(mb=self._limits.max_session_bytes // (1024 * 1024))
            )
```

- [ ] **Step 5: Replies.** Add `kept: bool = False  # held by a chat, so it does not expire while that chat exists`
  after `expires_at` in `FileEntry` (`files/contract.py`) and in `FileInfo` of both `pdf_merger/utils/models.py` and
  `media_downloader/utils/models.py`. Pass it where each is built: `kept=bool(file.holders)` in `files/domain.py`
  `_entry` and in the PDF `FileInfo.of`; `kept=bool(stored.holders)` in the media `FileInfo.of`.
- [ ] **Step 6:** Run `pytest -q tests/test_chat_holds.py tests/pdf_merger/test_file_store.py tests/media_downloader/test_file_store.py tests/media_downloader/test_service.py tests/test_files_capability.py tests/test_pdf_domain.py`.
  Expected: PASS.

---

### Task 2: Armory routes and access rule

**Files:** Create `armory/src/services/chat_holds.py`, `armory/src/holds_routes.py`. Modify `armory/src/run.py`,
`armory/tests/test_chat_holds.py`, `libs/citadel_auth/citadel_auth/policy.py`, its copies in
`{armory,legion,portcullis,stronghold,treasury}/src/citadel_auth/policy.py`, `libs/citadel_auth/tests/test_auth.py`.

**Interfaces — Consumes:** `hold` and `release` of Task 1. **Produces:** `POST /holds {uid, chat_id, file_ids}` →
`{"held": [...]}`; `POST /holds/release {uid, chat_ids}` or `{uid, all: true}` → `{"released": n}`; 503 when a store
fails.

- [ ] **Step 1: Write the failing route tests.** Add to the imports of `tests/test_chat_holds.py`:

```python
from starlette.applications import Starlette
from starlette.testclient import TestClient

from src import holds_routes
from src.services.chat_holds import ChatHolds, HoldTarget
from src.services.user_files.runtime import FilesRuntime
from src.services.user_files.service import Settings, chunks_of
from tests.auth_helpers import FreshHeaders
```

and append:

```python
STRONGHOLD = FreshHeaders(caller="stronghold")


@pytest.fixture
def runtime(tmp_path):
    runtime = FilesRuntime(Settings(store_dir=tmp_path / "routes", signing_key=b"x" * 32,
                                    public_base_url="http://testserver"))
    try:
        yield runtime
    finally:
        runtime.close()


def client_for(runtime, *extra):
    shared = HoldTarget("files", lambda action: runtime.call(action(runtime.files.store)), lambda uid: uid)
    app = Starlette()
    holds_routes.install_holds_routes(app, ChatHolds([shared, *extra]))
    return TestClient(app)


def test_stronghold_holds_and_releases_an_accounts_files(runtime):
    stored = runtime.call(runtime.files.upload("account-alice", "n.txt", chunks_of(b"hello")))
    body = {"uid": "account-alice", "chat_id": "chat-0001", "file_ids": [stored.file_id]}
    with client_for(runtime) as client:
        assert client.post("/holds", json=body, headers=STRONGHOLD).json() == {"held": [stored.file_id]}
        other = {"uid": "account-bob", "all": True}
        assert client.post("/holds/release", json=other, headers=STRONGHOLD).json() == {"released": 0}
        mine = {"uid": "account-alice", "chat_ids": ["chat-0001"]}
        assert client.post("/holds/release", json=mine, headers=STRONGHOLD).json() == {"released": 1}


def test_no_other_caller_and_no_bad_body_is_accepted(runtime):
    body = {"uid": "account-alice", "chat_id": "chat-0001", "file_ids": []}
    with client_for(runtime) as client:
        assert client.post("/holds", json=body).status_code == 401
        for caller in ("portcullis", "legion"):
            assert client.post("/holds", json=body, headers=FreshHeaders(caller=caller)).status_code == 403
        for path, bad in (("/holds", {"uid": "a"}), ("/holds", {**body, "file_ids": ["f_1"] * 501}),
                          ("/holds/release", {"uid": "a"}),
                          ("/holds/release", {"uid": "a", "all": True, "chat_ids": ["c"]})):
            assert client.post(path, json=bad, headers=STRONGHOLD).status_code == 422, bad


def test_a_store_that_fails_answers_503_after_the_others_are_done(runtime):
    def down(action):
        raise RuntimeError("media downloader is not available")

    stored = runtime.call(runtime.files.upload("account-alice", "n.txt", chunks_of(b"hello")))
    body = {"uid": "account-alice", "chat_id": "chat-0001", "file_ids": [stored.file_id]}
    with client_for(runtime, HoldTarget("media", down, lambda uid: "uid:" + uid)) as client:
        assert client.post("/holds", json=body, headers=STRONGHOLD).status_code == 503
    assert runtime.files.store.get(stored.file_id, "account-alice").holders == ("chat-0001",)
```

In `libs/citadel_auth/tests/test_auth.py` add `("armory", "stronghold", "/holds", True),` after the
`("armory", "stronghold", "/upload/pdf", True),` row of `test_policy_rows`, and append:

```python
@pytest.mark.parametrize("caller", ["portcullis", "legion"])
def test_only_stronghold_may_hold_chat_files(caller):
    from citadel_auth.policy import allowed

    assert not allowed("armory", caller, "/holds") and not allowed("armory", caller, "/holds/release")
```

- [ ] **Step 2:** Run `pytest -q tests/test_chat_holds.py` in `apps/armory`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** `services/chat_holds.py`:

```python
"""Chat holds across every file store: a held file lives until the last chat holding it is removed."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from typing import Any

from src.services.session_file_store import SessionFileStore

logger = logging.getLogger(__name__)

StoreAction = Callable[[SessionFileStore], Awaitable[Any]]


class HoldsUnavailable(Exception):
    """A store could not be reached; the caller retries (every call is safe to repeat)."""


@dataclass(frozen=True)
class HoldTarget:
    """One file store: how to run an action on its own loop, and how it names an account."""

    name: str
    run: Callable[[StoreAction], Any]  # blocking
    session: Callable[[str], str]


class ChatHolds:
    """Every method blocks; call it from a worker thread."""

    def __init__(self, targets: Collection[HoldTarget]) -> None:
        self._targets = tuple(targets)

    def hold(self, uid: str, chat_id: str, file_ids: Collection[str]) -> list[str]:
        results = self._each(uid, lambda store, session: store.hold(session, chat_id, file_ids))
        return sorted({file_id for held in results for file_id in held})

    def release(self, uid: str, chat_ids: Collection[str] | None) -> int:
        return sum(self._each(uid, lambda store, session: store.release(session, chat_ids)))

    def _each(self, uid: str, action: Callable[[SessionFileStore, str], Awaitable[Any]]) -> list[Any]:
        results, failed = [], []
        for target in self._targets:
            try:
                session = target.session(uid)
                results.append(target.run(lambda store: action(store, session)))
            except Exception:
                logger.exception("Chat holds: the %s store failed", target.name)
                failed.append(target.name)
        if failed:
            raise HoldsUnavailable(f"File storage is unavailable: {', '.join(failed)}")
        return results
```

`holds_routes.py`:

```python
"""POST /holds and /holds/release: Stronghold says which files a chat keeps. Core routes, not tools.

The account is in the body because Stronghold also calls these in the background, where no user request exists; the
access policy lets no other service reach them."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.citadel_auth import current_caller
from src.config import settings
from src.services.chat_holds import ChatHolds, HoldsUnavailable, HoldTarget, StoreAction
from src.services.service_auth import install_auth
from src.services.user_files import runtime as files_runtime

Id = Annotated[str, Field(min_length=1, max_length=64)]


class HoldBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    uid: Id
    chat_id: Id
    file_ids: list[Id] = Field(max_length=500)


class ReleaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    uid: Id
    chat_ids: list[Id] = Field(default_factory=list, max_length=500)
    all: bool = False

    @model_validator(mode="after")
    def one_way(self) -> ReleaseBody:
        if self.all == bool(self.chat_ids):
            raise ValueError("Send chat_ids or all: true.")
        return self


def _shared(action: StoreAction):
    runtime = files_runtime.get_runtime(settings)
    return runtime.call(action(runtime.files.store))


def _media(action: StoreAction):
    # Imported late: the downloader's dependencies may be missing, and then only its store is unavailable.
    from src.capabilities.media_downloader.utils.media_downloads import get_runtime

    return get_runtime().call(lambda service: action(service.store))


def default_holds() -> ChatHolds:
    return ChatHolds((HoldTarget("files", _shared, lambda uid: uid),
                      HoldTarget("media", _media, lambda uid: "uid:" + uid)))


async def _answer(request: Request, model: type[BaseModel], action: Callable[..., dict]) -> JSONResponse:
    caller = current_caller()
    if caller is None:
        return JSONResponse({"error": "Missing authenticated service caller"}, status_code=401)
    if caller.name != "stronghold":
        return JSONResponse({"error": "Only Stronghold keeps chat files"}, status_code=403)
    try:
        body = model.model_validate_json(await request.body())
    except ValidationError:
        return JSONResponse({"error": "Invalid request"}, status_code=422)
    try:
        return JSONResponse(await asyncio.to_thread(action, body))
    except HoldsUnavailable as error:
        return JSONResponse({"error": str(error)}, status_code=503)


def install_holds_routes(app: Starlette, holds: ChatHolds | None = None) -> None:
    holds = holds or default_holds()
    install_auth(app)

    async def hold(request: Request) -> JSONResponse:
        return await _answer(request, HoldBody,
                             lambda body: {"held": holds.hold(body.uid, body.chat_id, body.file_ids)})

    async def release(request: Request) -> JSONResponse:
        return await _answer(request, ReleaseBody, lambda body: {
            "released": holds.release(body.uid, None if body.all else body.chat_ids)})

    app.add_route("/holds", hold, methods=["POST"])
    app.add_route("/holds/release", release, methods=["POST"])
```

`run.py`: add `from src.holds_routes import install_holds_routes` between the `file_routes` and `help_routes` imports
(alphabetical order of the other lines), and after `install_file_routes(app)`:

```python
        # Where Stronghold says which files its chats keep. See holds_routes.py.
        install_holds_routes(app)
```

`libs/citadel_auth/citadel_auth/policy.py`: change `"stronghold": Rule(("/mcp", "/upload"), True),` under `armory` to

```python
        "stronghold": Rule(("/mcp", "/upload", "/holds"), True),
```

then copy the file over all five copies:

```bash
for app in armory legion portcullis stronghold treasury; do cp libs/citadel_auth/citadel_auth/policy.py apps/$app/src/citadel_auth/policy.py; done
```

- [ ] **Step 4:** Run `pytest -q tests/test_chat_holds.py tests/test_citadel_auth_in_sync.py` in `apps/armory`;
  `pytest -q tests/test_auth.py` in `libs/citadel_auth`; `pytest -q tests/test_citadel_auth_in_sync.py` in each of
  `apps/legion`, `apps/portcullis`, `apps/stronghold`, `apps/treasury` that has that file. Expected: PASS.

---

### Task 3: Stronghold finds file ids and queues the calls

**Files:** Create `stronghold/src/chats/file_refs.py`, `chats/file_holds.py`,
`stronghold/tests/test_chat_file_holds.py`. Modify `chats/store.py`, `schema/models.py`, `schema/catalog.py`.

**Interfaces — Produces:** `file_ids(messages) -> list[str]`; `ChatFileHolds(store)` with `hold(owner, chat_id,
file_ids)`, `release(owner, chat_id)`, `release_account(owner)`, `pending() -> list[dict]`, `done(doc)`, event `added`;
constants `HOLD`, `RELEASE`, `RELEASE_ALL`; `ChatStore(store, shares, holds=None)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_chat_file_holds.py`:

```python
"""Chat file holds: which files a transcript keeps, the queue of calls to Armory and the task that sends them."""

from __future__ import annotations

import json

from src.chats.file_holds import ChatFileHolds
from src.chats.file_refs import file_ids
from src.chats.store import ChatStore
from src.shares.store import ShareStore

F1, F2, F3 = ("f_" + letter * 32 for letter in "abc")


def with_file(file_id: str = F1) -> list[dict]:
    return [{"role": "user", "content": f"[File file_id: {file_id} | table]"}, {"role": "assistant", "content": "ok"}]


def chat_store(db_gateway):
    holds = ChatFileHolds(db_gateway)
    return ChatStore(db_gateway, ShareStore(db_gateway), holds), holds


async def queued(holds) -> list[tuple]:
    return sorted((doc["op"], doc["chat_id"] or "", doc["file_ids"]) for doc in await holds.pending())


def test_file_ids_come_from_text_arguments_and_results_but_not_from_listings():
    messages = [
        {"role": "user", "content": f"see\n{F1}"},
        {"role": "assistant", "content": "done", "steps": [
            {"tool": "main__tool_tables_rows", "arguments": {"table_id": F2}, "result": "ok"},
            {"tool": "main__tool_files_list", "arguments": {}, "result": json.dumps({"files": [{"file_id": F3}]})},
        ]},
    ]

    assert file_ids(messages) == [F1, F2]


async def test_saving_queues_a_hold_and_removing_the_chat_queues_a_release(db_gateway):
    chats, holds = chat_store(db_gateway)
    await chats.put("u-1", "chat-0001", "T", None, with_file())
    assert await queued(holds) == [("hold", "chat-0001", [F1])]

    await chats.replace_messages("u-1", "chat-0001", with_file() + with_file(F2))
    assert await queued(holds) == [("hold", "chat-0001", [F1, F2])]

    await chats.replace_messages("u-1", "chat-0001", [])  # the hold stays when the message goes
    await chats.delete("u-1", "chat-0001")
    assert await queued(holds) == [("release", "chat-0001", [])]


async def test_a_chat_without_files_queues_nothing(db_gateway):
    chats, holds = chat_store(db_gateway)
    await chats.put("u-1", "chat-0001", "T", None, [{"role": "user", "content": "hello"}])
    await chats.delete("u-1", "chat-0001")
    await chats.purge_owner("u-1")

    assert await queued(holds) == []


async def test_a_branch_holds_and_every_way_of_removing_chats_releases(db_gateway):
    chats, holds = chat_store(db_gateway)
    await chats.put("u-1", "chat-0001", "T", None, with_file())
    branch = (await chats.branch("u-1", "chat-0001", 1))["chat_id"]
    assert ("hold", branch, [F1]) in await queued(holds)

    folder = await chats.create_folder("u-1", "Work")
    await chats.update("u-1", branch, {"folder_id": folder["id"]})
    await chats.delete_folder("u-1", folder["id"], set())
    assert ("release", branch, []) in await queued(holds)

    await chats.delete_all("u-1")
    assert ("release", "chat-0001", []) in await queued(holds)

    await chats.put("u-1", "chat-0002", "T", None, with_file())
    await chats.purge_owner("u-1")
    assert ("release_all", "", []) in await queued(holds)


async def test_a_queue_that_cannot_be_written_does_not_fail_the_chat(db_gateway):
    from src.document_store import DbGatewayError

    class Broken(ChatFileHolds):
        async def hold(self, owner, chat_id, ids):
            raise DbGatewayError("no storage")

    chats = ChatStore(db_gateway, ShareStore(db_gateway), Broken(db_gateway))

    assert (await chats.put("u-1", "chat-0001", "T", None, with_file()))["message_count"] == 2
```

- [ ] **Step 2:** Run `pytest -q tests/test_chat_file_holds.py` in `apps/stronghold`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** `chats/file_refs.py`:

```python
"""The stored files a chat mentions: what its holds are taken on."""

from __future__ import annotations

import json
import re
from typing import Any

_FILE_ID = re.compile(r"f_[0-9a-f]{32}")
# Their results name every file the account has; counting them would keep all of them with one chat.
# shortcut: a batch step that lists files still counts; filter its rows too if that keeps too much.
_LISTINGS = ("tool_files_list", "tool_pdf_listFiles", "tool_media_listFiles", "tool_media_packages")


def file_ids(messages: list[dict[str, Any]]) -> list[str]:
    """Every file id the messages mention, sorted."""
    found: set[str] = set()
    for message in messages:
        parts: list[Any] = [{k: v for k, v in message.items() if k != "steps"}]
        steps = message.get("steps")
        for step in steps if isinstance(steps, list) else []:
            if isinstance(step, dict) and str(step.get("tool", "")).endswith(_LISTINGS):
                step = {k: v for k, v in step.items() if k != "result"}
            parts.append(step)
        found.update(_FILE_ID.findall(json.dumps(parts, ensure_ascii=False)))
    return sorted(found)
```

`chats/file_holds.py`:

```python
"""Calls to Armory that wait to be sent: which files each chat keeps, and which chats let theirs go.

One document per chat (and one per removed account), so a newer call replaces an older one."""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

from src.document_store import DocumentStore
from src.schema.models import ChatFileHoldDoc, checked

HOLDS = "chat_file_holds"
HOLD, RELEASE, RELEASE_ALL = "hold", "release", "release_all"
_PAGE = 100


class ChatFileHolds:
    def __init__(self, store: DocumentStore) -> None:
        self._store = store
        # A replacement must not land between `done` reading a document and deleting it.
        self._lock = asyncio.Lock()
        self.added = asyncio.Event()

    async def hold(self, owner: str, chat_id: str, file_ids: list[str]) -> None:
        await self._put(owner, chat_id, HOLD, file_ids)

    async def release(self, owner: str, chat_id: str) -> None:
        await self._put(owner, chat_id, RELEASE)

    async def release_account(self, owner: str) -> None:
        await self._put(owner, None, RELEASE_ALL)

    async def pending(self) -> list[dict[str, Any]]:
        docs: list[dict[str, Any]] = []
        while True:
            page = await self._store.query(HOLDS, limit=_PAGE, offset=len(docs))
            docs += page
            if len(page) < _PAGE:
                return docs

    async def done(self, doc: dict[str, Any]) -> None:
        """Removes a sent call, unless a newer one replaced it meanwhile."""
        async with self._lock:
            current = await self._store.get(HOLDS, doc["key"])
            if current is not None and current["version"] == doc["version"]:
                await self._store.delete(HOLDS, doc["key"])

    async def _put(self, owner: str, chat_id: str | None, op: str, file_ids: list[str] | None = None) -> None:
        key = f"{owner}:{chat_id or '*'}"
        doc = checked(ChatFileHoldDoc, {"key": key, "owner": owner, "chat_id": chat_id, "op": op,
                                        "file_ids": file_ids or [], "version": secrets.token_hex(8)})
        async with self._lock:
            await self._store.put(HOLDS, key, doc)
        self.added.set()
```

`schema/models.py`: add `Literal` to the `typing` import and, after `ChatFolderDoc`:

```python
class ChatFileHoldDoc(Doc):
    """`chat_file_holds`: a call to Armory still to be sent."""

    chat_id: str | None
    op: Literal["hold", "release", "release_all"]
    file_ids: list[str]
    version: str = Field(min_length=1)
```

`schema/catalog.py`: add `ChatFileHoldDoc` to the models import and, after the `chat_folders` line:

```python
    # The purge route puts one release here; it leaves when Armory accepts it.
    Collection("chat_file_holds", "chats", "<owner uid>:<chat id or *>", ChatFileHoldDoc, "/chats/accounts/{uid}"),
```

`chats/store.py`:

Imports: `import logging`; `from collections.abc import Awaitable`; `from src.chats.file_holds import ChatFileHolds`;
`from src.chats.file_refs import file_ids`; change the document store import to
`from src.document_store import DbGatewayError, DocumentStore`. After the constants:

```python
logger = logging.getLogger(__name__)
```

Constructor:

```python
class ChatStore:
    def __init__(self, store: DocumentStore, shares: ShareStore, holds: ChatFileHolds | None = None) -> None:
        self._store = store
        self._shares = shares
        self._holds = holds
```

In `put` and in `replace_messages` replace `await self._save(doc, messages)` with
`await self._save_messages(doc, messages)`. Add before `_save`:

```python
    async def _save_messages(self, doc: dict[str, Any], messages: list[ChatMessage]) -> None:
        """Saves a transcript and queues the holds on the files it mentions."""
        ids = file_ids(messages) if self._holds else []
        if ids:
            doc["holds_files"] = True  # so removing this chat releases them
        await self._save(doc, messages)
        if ids:
            await self._queue(self._holds.hold(doc["owner"], doc["chat_id"], ids))

    async def _queue(self, call: Awaitable[None]) -> None:
        """A call that cannot be queued never fails the chat action."""
        try:
            await call
        except DbGatewayError as error:
            logger.warning("A chat file hold was not queued: %s", error)
```

Replace the loop of `_remove`:

```python
        for chat_id in chat_ids:
            doc = await self._store.get(CHATS, _key(owner, chat_id)) if self._holds else None
            await self._store.delete(MESSAGES, _key(owner, chat_id))
            await self._store.delete(CHATS, _key(owner, chat_id))
            if doc is not None and doc.get("holds_files"):
                await self._queue(self._holds.release(owner, chat_id))
```

In `purge_owner`, before the loop:

```python
        held = self._holds is not None and any(d.get("holds_files") for d in await self._all(CHATS, owner))
```

and after the loop (outside it):

```python
        if held:
            await self._queue(self._holds.release_account(owner))
```

- [ ] **Step 4:** Run `pytest -q tests/test_chat_file_holds.py tests/test_chats.py tests/test_schema.py`.
  Expected: PASS.

---

### Task 4: Stronghold sends the calls

**Files:** Create `stronghold/src/chats/armory_holds.py`, `chats/hold_sender.py`. Modify `stronghold/src/api.py`,
`stronghold/tests/test_chat_file_holds.py`.

**Interfaces — Consumes:** Task 2 routes, Task 3 queue, `ChatStore.exists`. **Produces:** `ArmoryHolds(client,
keyring)` with `hold(uid, chat_id, file_ids)`, `release(uid, chat_ids)`, `release_all(uid)`; errors `HoldsUnreachable`,
`HoldNotAccepted`, `HoldRefused`; `HoldSender(queue, armory, chat_exists)` with `send_pending() -> bool` and `run()`.

- [ ] **Step 1: Write the failing tests.** Add to the imports of `tests/test_chat_file_holds.py`:

```python
import asyncio
import time

import httpx
import pytest

from src.chats.armory_holds import ArmoryHolds, HoldNotAccepted, HoldRefused, HoldsUnreachable
from src.chats.hold_sender import HoldSender
```

and append:

```python
class FakeHolds:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.fail: Exception | None = None
        self.during = None

    async def _call(self, call: tuple) -> None:
        if self.during:
            await self.during()
        if self.fail:
            raise self.fail
        self.calls.append(call)

    async def hold(self, uid, chat_id, ids):
        await self._call(("hold", uid, chat_id, len(ids)))

    async def release(self, uid, chat_ids):
        await self._call(("release", uid, chat_ids))

    async def release_all(self, uid):
        await self._call(("release_all", uid))


def sender(db_gateway, *existing: str):
    queue, armory = ChatFileHolds(db_gateway), FakeHolds()

    async def exists(owner, chat_id):
        return chat_id in existing

    return queue, armory, HoldSender(queue, armory, exists, idle=5.0, first_retry=0.01)


async def test_a_hold_is_sent_in_groups_and_leaves_the_queue(db_gateway):
    queue, armory, send = sender(db_gateway, "chat-0001")
    await queue.hold("u-1", "chat-0001", [f"f_{n:032x}" for n in range(501)])
    await queue.release("u-1", "chat-0002")
    await queue.release_account("u-2")

    assert await send.send_pending() is True
    assert sorted(armory.calls) == [("hold", "u-1", "chat-0001", 1), ("hold", "u-1", "chat-0001", 500),
                                    ("release", "u-1", ["chat-0002"]), ("release_all", "u-2")]
    assert await queue.pending() == []


@pytest.mark.parametrize(("error", "complete", "left"), [
    (HoldsUnreachable(), False, 1), (HoldNotAccepted(), False, 1), (HoldRefused(), True, 0)])
async def test_a_failed_call_stays_and_a_refused_one_is_dropped(db_gateway, error, complete, left):
    queue, armory, send = sender(db_gateway, "chat-0001")
    await queue.hold("u-1", "chat-0001", [F1])
    armory.fail = error

    assert await send.send_pending() is complete
    assert len(await queue.pending()) == left


async def test_calls_that_no_longer_apply_are_dropped(db_gateway):
    queue, armory, send = sender(db_gateway, "chat-back")
    await queue.hold("u-1", "chat-gone", [F1])
    await queue.release("u-1", "chat-back")

    assert await send.send_pending() is True
    assert armory.calls == [] and await queue.pending() == []


async def test_a_call_replaced_while_being_sent_stays_queued(db_gateway):
    queue, armory, send = sender(db_gateway, "chat-0001")
    await queue.hold("u-1", "chat-0001", [F1])
    armory.during = lambda: queue.release("u-1", "chat-0001")

    await send.send_pending()

    assert [doc["op"] for doc in await queue.pending()] == ["release"]


async def test_the_running_sender_wakes_for_a_new_call_and_retries(db_gateway):
    queue, armory, send = sender(db_gateway, "chat-0001")
    armory.fail = HoldsUnreachable()
    task = asyncio.create_task(send.run())
    try:
        await queue.hold("u-1", "chat-0001", [F1])
        await asyncio.sleep(0.05)
        armory.fail = None
        async with asyncio.timeout(2):
            while await queue.pending():
                await asyncio.sleep(0.01)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert armory.calls == [("hold", "u-1", "chat-0001", 1)]


@pytest.mark.parametrize(("status", "error"), [(200, None), (400, HoldRefused), (422, HoldRefused),
                                               (401, HoldNotAccepted), (404, HoldNotAccepted),
                                               (503, HoldNotAccepted), (None, HoldsUnreachable)])
async def test_the_armory_client_sorts_the_answers(auth_stack, status, error):
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status is None:
            raise httpx.ConnectError("down")
        return httpx.Response(status, json={})

    async with httpx.AsyncClient(base_url="http://armory", transport=httpx.MockTransport(answer)) as http:
        client = ArmoryHolds(http, auth_stack["stronghold"])
        if error:
            with pytest.raises(error):
                await client.release("u-1", ["chat-0001"])
        else:
            await client.release("u-1", ["chat-0001"])

    assert seen[0].url.path == "/holds/release" and "x-citadel-requester" not in seen[0].headers
    assert json.loads(seen[0].content) == {"uid": "u-1", "chat_ids": ["chat-0001"]}


def test_the_app_sends_a_hold_after_a_chat_is_saved(client, armory):
    armory.handler = lambda request: httpx.Response(200, json={"held": []})

    assert client.put("/chats/chat-0001-aaaa", json={"title": "T", "messages": with_file()}).status_code == 200

    deadline = time.monotonic() + 3
    while not (sent := [r for r in armory.requests if r.url.path == "/holds"]) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert sent and json.loads(sent[0].content)["file_ids"] == [F1]
```

- [ ] **Step 2:** Run `pytest -q tests/test_chat_file_holds.py`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** `chats/armory_holds.py`:

```python
"""Armory's hold routes, called as the Stronghold service with the account in the body."""

from __future__ import annotations

import httpx

from src.service_auth import authenticate

_TIMEOUT = 30.0


class HoldsUnreachable(Exception):
    """Armory did not answer; nothing else will get through either."""


class HoldNotAccepted(Exception):
    """Armory answered but could not take the call now: retry it."""


class HoldRefused(Exception):
    """Armory says the call itself is wrong: retrying cannot help."""


class ArmoryHolds:
    def __init__(self, client: httpx.AsyncClient, keyring=None) -> None:
        self._client = authenticate(client, "armory", keyring)

    async def hold(self, uid: str, chat_id: str, file_ids: list[str]) -> None:
        await self._post("/holds", {"uid": uid, "chat_id": chat_id, "file_ids": file_ids})

    async def release(self, uid: str, chat_ids: list[str]) -> None:
        await self._post("/holds/release", {"uid": uid, "chat_ids": chat_ids})

    async def release_all(self, uid: str) -> None:
        await self._post("/holds/release", {"uid": uid, "all": True})

    async def _post(self, path: str, body: dict) -> None:
        try:
            response = await self._client.post(path, json=body, timeout=_TIMEOUT, follow_redirects=False)
        except httpx.HTTPError as error:
            raise HoldsUnreachable(error.__class__.__name__) from error
        if response.status_code in (400, 422):
            raise HoldRefused(f"armory answered {response.status_code}")
        if response.status_code != 200:  # an older Armory without the route answers 404
            raise HoldNotAccepted(f"armory answered {response.status_code}")
```

`chats/hold_sender.py`:

```python
"""One background task that sends the queued chat file holds to Armory and retries until they are accepted."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any

from src.chats.armory_holds import ArmoryHolds, HoldNotAccepted, HoldRefused, HoldsUnreachable
from src.chats.file_holds import HOLD, RELEASE_ALL, ChatFileHolds

logger = logging.getLogger(__name__)

_GROUP = 500  # ids per call, Armory's limit
_MAX_RETRY = 300.0


class HoldSender:
    def __init__(self, queue: ChatFileHolds, armory: ArmoryHolds,
                 chat_exists: Callable[[str, str], Awaitable[bool]], *,
                 idle: float = 300.0, first_retry: float = 5.0) -> None:
        self._queue = queue
        self._armory = armory
        self._chat_exists = chat_exists
        self._idle = idle
        self._first_retry = first_retry

    async def send_pending(self) -> bool:
        """One pass over the queue; False when something has to be tried again."""
        complete = True
        for doc in await self._queue.pending():
            try:
                await self._send(doc)
            except HoldsUnreachable:
                return False
            except HoldNotAccepted as error:
                logger.warning("Chat file hold %s waits: %s", doc["key"], error)
                complete = False
                continue
            except HoldRefused as error:
                logger.error("Chat file hold %s dropped: %s", doc["key"], error)
            await self._queue.done(doc)
        return complete

    async def run(self) -> None:
        """Until cancelled: send, then sleep until a new call is queued; after a failure wait longer each time."""
        delay = self._first_retry
        while True:
            self._queue.added.clear()
            try:
                complete = await self.send_pending()
            except Exception:
                logger.exception("Sending chat file holds failed")
                complete = False
            if complete:
                delay = self._first_retry
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._queue.added.wait(), self._idle)
            else:
                await asyncio.sleep(delay)
                delay = min(delay * 2, _MAX_RETRY)

    async def _send(self, doc: dict[str, Any]) -> None:
        """Sends one call; one that no longer applies sends nothing."""
        owner, chat_id = doc["owner"], doc["chat_id"]
        if doc["op"] == RELEASE_ALL:
            await self._armory.release_all(owner)
        elif doc["op"] == HOLD:
            if await self._chat_exists(owner, chat_id):
                ids = doc["file_ids"]
                for start in range(0, len(ids), _GROUP):
                    await self._armory.hold(owner, chat_id, ids[start:start + _GROUP])
        elif not await self._chat_exists(owner, chat_id):
            await self._armory.release(owner, [chat_id])
```

`api.py`:

Imports, with the other `src.chats` lines:

```python
from src.chats.armory_holds import ArmoryHolds
from src.chats.file_holds import ChatFileHolds
from src.chats.hold_sender import HoldSender
```

Replace `app.state.chats = ChatStore(app.state.store, app.state.shares)` with:

```python
        app.state.file_holds = ChatFileHolds(app.state.store)
        app.state.chats = ChatStore(app.state.store, app.state.shares, app.state.file_holds)
```

Directly before `app.state.mcp = build_server(app, settings.host)`:

```python
        hold_sender = HoldSender(app.state.file_holds, ArmoryHolds(armory_client, keyring), app.state.chats.exists)
        hold_task = asyncio.create_task(hold_sender.run())
```

In the `finally` block, after `await app.state.turns.shutdown()`:

```python
            hold_task.cancel()
            await asyncio.gather(hold_task, return_exceptions=True)
```

- [ ] **Step 4:** Run `pytest -q tests/test_chat_file_holds.py tests/test_chats.py tests/test_schema.py tests/test_turns.py tests/test_attachments.py`.
  Expected: PASS.

---

### Task 5: Docs and the one commit

- [ ] **Step 1:** In `apps/armory/src/capabilities/files/README.md`, after the paragraph that ends
  "Switching the capability off removes these tools and image viewing.", add:

```markdown
Chats keep files. Stronghold calls `POST /holds` and `POST /holds/release` (core routes, Stronghold only); a held file
never expires and is deleted when the last chat holding it is removed. The same holds apply to media downloads. A
listing marks a held file `kept`. Held files count toward the account's size cap.
```

- [ ] **Step 2:** In the spec, replace
  `- One small class finds the file ids (`f_` and 32 hex characters) in a list of messages, skipping the listing tools'`
  with `- One small function finds the file ids (`f_` and 32 hex characters) in a list of messages, skipping the listing tools'`,
  and replace
  "Every transcript save (`put`, `replace_messages`, and so `branch`) queues a hold; every chat removal queues a
  release." with "Every transcript save (`put`, `replace_messages`, and so `branch`) queues a hold; removing a chat that
  queued one queues a release."
- [ ] **Step 3:** Commit everything once:

```bash
git add apps/armory apps/legion apps/portcullis apps/stronghold apps/treasury libs/citadel_auth docs/superpowers
git commit -m "feat(files): chats keep their files until they are removed"
```

  End the commit message with the attribution line the session gives.

- [ ] **Step 4:** Report what changed, what was run and what was not. Deploy: every service with a `citadel_auth` copy is
  rebuilt (`git pull`, `docker compose up -d --build`); no new Ember installer. Ask before publishing.
