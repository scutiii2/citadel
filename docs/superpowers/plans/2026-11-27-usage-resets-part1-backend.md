# Usage resets, Part 1: Stronghold and Portcullis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task, in one
> session. Steps use checkbox (`- [ ]`) syntax for tracking. No subagent review, no commit per task.

**Goal:** Stronghold keeps free resets, limit boosts and cached-token weighting, and Portcullis serves them to users and
administrators.

**Architecture:** Pure rules live in `usage/allowance.py`; `usage/allowances.py` stores one document per account under a
per-account lock; `UsageService` uses both when it counts a window. Portcullis passes user calls through and turns admin
recipients into account uids.

**Tech Stack:** Python, FastAPI, Pydantic, pytest; Treasury document store (equality filters only).

**Spec:** `docs/superpowers/specs/2026-11-27-usage-resets-and-savings-design.md`

## Global Constraints

- Windows are 6 hours and 7 days; a base limit of 0 is unlimited and stays unlimited under a boost.
- Counted tokens = `total_tokens - floor(cached_input_tokens * (1 - cached_token_weight))`; weight 0 to 1, default 0.1.
- Reset kinds: `six_hour`, `weekly`, `both`. At most 100 unused resets per account; 1 to 20 per send.
- Boost percent 1 to 1000; the highest active boost applies; they do not add up.
- Only a chat turn start and a Triage Assistant question spend a reset automatically.
- Admin posts take 1 to 500 uids and answer `{"done": n, "failed": [...]}`.
- Admin routes in Portcullis need `settings.manage`; "all users" means enabled accounts.
- Out of scope here: Stronghold Admin screens, Ember screens, the other token savings (Parts 2 to 4). Until Ember has
  its switch, no account has automatic use on, so no reset notice is shown yet.
- Tests run per task only: `cd apps/<service> && UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q <files>`.

## Files

| File | Responsibility |
|---|---|
| `apps/stronghold/src/usage/settings.py` | new setting `cached_token_weight` |
| `apps/stronghold/src/usage/allowance.py` (new) | resets, boosts, cleared times: pure rules |
| `apps/stronghold/src/usage/allowances.py` (new) | storage and the per-account lock |
| `apps/stronghold/src/usage/service.py` | counted tokens, effective limits, admitting, spending, admin actions |
| `apps/stronghold/src/usage/routes.py` | user routes |
| `apps/stronghold/src/usage/allowance_routes.py` (new) | admin routes |
| `apps/stronghold/src/usage/limits.py` | 429 text |
| `apps/stronghold/src/usage/rows.py`, `schema/models.py`, `schema/catalog.py` | cached count, new collection |
| `apps/stronghold/src/turns/engine.py`, `turns/routes.py`, `triage/routes.py` | spend and notice |
| `apps/portcullis/src/services/usage_rows.py` | cached count |
| `apps/portcullis/src/routes/usage.py`, `routes/usage_allowances.py` (new), `app.py` | user and admin routes |

---

### Task 1: Cached counts reach usage rows, and the weight setting

**Files:** Modify `stronghold/src/usage/settings.py`, `usage/rows.py`, `usage/routes.py`, `schema/models.py`,
`portcullis/src/services/usage_rows.py`. Create `stronghold/tests/test_usage_allowances.py`.

**Interfaces — Produces:** rows may hold `cached_input_tokens: int | None`; `UsageSettings.cached_token_weight: float`.

- [ ] **Step 1: Write the failing tests** (`apps/stronghold/tests/test_usage_allowances.py`)

```python
"""Free resets, limit boosts and cached-token weighting."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from src.usage import service as usage_service
from src.usage.rows import stored_rows
from src.usage.settings import PricingSettings, Pricing, UsageSettings
from tests.conftest import IDENTITY, FakeDbGateway

NOW = datetime(2026, 3, 15, 10, 0, 0)
UID = IDENTITY["uid"]


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(usage_service, "utcnow", clock)
    return clock


def row(tokens: int = 100, **extra) -> dict:
    return {"agent": "claude", "provider_id": "claude", "model": "m", "total_tokens": tokens, **extra}


def record(client: TestClient, rows: list[dict], turn: str = "t1") -> None:
    answer = client.post("/usage/records", json={"turn_id": turn, "kind": "chat", "chat_id": None, "rows": rows})
    assert answer.status_code == 201, answer.text


def mine(client: TestClient) -> dict:
    return client.get("/usage").json()


def test_cached_input_counts_at_the_weight_toward_limits_only(client: TestClient, clock: Clock) -> None:
    record(client, [row(1000, input_tokens=900, output_tokens=100, cached_input_tokens=800), row(50, agent="old")])

    usage = mine(client)

    assert usage["six_hour"]["used"] == usage["weekly"]["used"] == 330  # 1000 - 720, and 50 in full
    assert usage["report"]["total_tokens"] == 1050
    assert usage["cached_token_weight"] == 0.1


def test_the_weight_is_a_setting(client: TestClient, clock: Clock) -> None:
    record(client, [row(1000, cached_input_tokens=800)])

    assert client.put("/admin/usage-settings", json={"usage": {"cached_token_weight": 1}}).status_code == 200
    assert mine(client)["six_hour"]["used"] == 1000
    for bad in (-0.1, 1.1, "x", True):
        assert client.put("/admin/usage-settings", json={"usage": {"cached_token_weight": bad}}).status_code == 400


def test_the_cached_count_is_copied_from_the_agents_answer() -> None:
    rows = stored_rows({"agent_usage": [{"agent_id": "a", "total_tokens": 10, "cached_input_tokens": 6},
                                        {"agent_id": "b", "total_tokens": 5}]})

    assert [r["cached_input_tokens"] for r in rows] == [6, None]
```

- [ ] **Step 2:** Run `pytest -q tests/test_usage_allowances.py` in `apps/stronghold`. Expected: FAIL
  (`cached_token_weight` missing, used 1050).
- [ ] **Step 3: Implement.**

`usage/settings.py`, in `UsageSettings` after `auto_summarize_ratio`:

```python
    # How much of a row's cached input counts toward the limits: a provider bills a cache read at about a tenth.
    cached_token_weight: float = 0.1
```

In `from_config`, before the `return`, and pass it to `cls(...)`:

```python
        weight = raw.get("cached_token_weight", cls.cached_token_weight)
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 0 <= weight <= 1:
            raise ValueError("usage.cached_token_weight must be 0 to 1")
        return cls(**limits, max_context_tokens_per_chat=context, auto_summarize_ratio=float(ratio),
                   cached_token_weight=float(weight))
```

`usage/rows.py` and `portcullis/src/services/usage_rows.py`, in the `agent_usage` row after `"output_tokens"`:

```python
                    "cached_input_tokens": _int(entry.get("cached_input_tokens")),
```

and in the totals-only row after `"output_tokens"`:

```python
                "cached_input_tokens": _int(result.get("cached_input_tokens")),
```

`usage/routes.py`, in `UsageRow` after `output_tokens`:

```python
    cached_input_tokens: int | None = Field(default=None, ge=0)
```

`schema/models.py`, in `UsageRecordDoc` after `output_tokens`:

```python
    cached_input_tokens: int | None = Field(default=None, ge=0)
```

The counting itself arrives in Task 3; the first two tests stay red until then.

---

### Task 2: The rules of resets and boosts

**Files:** Create `stronghold/src/usage/allowance.py`, `stronghold/tests/test_usage_allowance_rules.py`.

**Interfaces — Produces:**
`WINDOWS: tuple[str, str]`, `KINDS: dict[str, tuple[str, ...]]`, `AllowanceError`, `ResetNotFound`, `NothingToReset`,
`Reset(id, kind, granted_at, expires_at)` with `.covers`, `Boost(id, windows, percent, granted_at, ends_at)`,
`Allowance(owner, resets, boosts, cleared, auto_use)` with `from_doc(owner, doc|None)`, `to_doc()`,
`live_resets(now)`, `live_boosts(now)`, `find(reset_id, now)`, `boost(window, now)`, `limit(window, base, now)`,
`grant(kind, count, expires_at, now)`, `add_boost(windows, percent, ends_at, now)`, `remove_reset(id)`,
`remove_boost(id)`, `clear(windows, now)`, `use(reset_id, now) -> Reset`, `plan(blocked, now) -> tuple[Reset, ...]`,
`prune(now)`.

- [ ] **Step 1: Write the failing tests** (`tests/test_usage_allowance_rules.py`)

```python
"""The pure rules: which reset is spent, what a boost does, what expires."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.usage.allowance import Allowance, AllowanceError, ResetNotFound

NOW = datetime(2026, 3, 15, 10, 0, 0)
DAY = timedelta(days=1)


def holding(*kinds: str, auto: bool = True) -> Allowance:
    allowance = Allowance("u", auto_use=auto)
    for kind in kinds:
        allowance.grant(kind, 1, None, NOW)
    return allowance


@pytest.mark.parametrize("held, blocked, spent", [
    (("six_hour", "both"), {"six_hour"}, ["six_hour"]),
    (("both",), {"six_hour"}, ["both"]),
    (("weekly",), {"six_hour"}, []),
    (("weekly", "both"), {"weekly"}, ["weekly"]),
    (("six_hour", "weekly", "both"), {"six_hour", "weekly"}, ["both"]),
    (("six_hour", "weekly"), {"six_hour", "weekly"}, ["six_hour", "weekly"]),
    (("six_hour",), {"six_hour", "weekly"}, []),
    (("both",), set(), []),
])
def test_which_resets_unblock_an_account(held, blocked, spent) -> None:
    assert [r.kind for r in holding(*held).plan(blocked, NOW)] == spent


def test_the_soonest_expiry_goes_first_and_an_expired_reset_is_ignored() -> None:
    allowance = Allowance("u")
    allowance.grant("six_hour", 1, None, NOW)
    allowance.grant("six_hour", 1, NOW + 2 * DAY, NOW)
    allowance.grant("six_hour", 1, NOW + DAY, NOW)

    assert allowance.plan({"six_hour"}, NOW)[0].expires_at == NOW + DAY
    assert allowance.plan({"six_hour"}, NOW + DAY)[0].expires_at == NOW + 2 * DAY
    assert len(allowance.live_resets(NOW + 3 * DAY)) == 1


def test_using_a_reset_clears_its_windows_and_removes_it() -> None:
    allowance = holding("both")
    reset = allowance.live_resets(NOW)[0]

    allowance.use(reset.id, NOW)

    assert allowance.cleared == {"six_hour": NOW, "weekly": NOW} and not allowance.resets
    with pytest.raises(ResetNotFound):
        allowance.use(reset.id, NOW)


def test_an_account_holds_at_most_100_resets() -> None:
    allowance = Allowance("u")
    allowance.grant("weekly", 100, None, NOW)

    with pytest.raises(AllowanceError):
        allowance.grant("weekly", 1, None, NOW)
    assert len(allowance.resets) == 100


def test_the_highest_active_boost_applies_and_unlimited_stays_unlimited() -> None:
    allowance = Allowance("u")
    allowance.add_boost(("six_hour",), 50, NOW + DAY, NOW)
    allowance.add_boost(("six_hour", "weekly"), 20, NOW + 2 * DAY, NOW)

    assert allowance.limit("six_hour", 100, NOW) == 150
    assert allowance.limit("weekly", 100, NOW) == 120
    assert allowance.limit("six_hour", 100, NOW + DAY) == 120
    assert allowance.limit("six_hour", 0, NOW) == 0
    assert allowance.limit("six_hour", 100, NOW + 2 * DAY) == 100


def test_the_document_round_trips_and_pruning_drops_what_ended() -> None:
    allowance = holding("six_hour")
    allowance.grant("weekly", 1, NOW + DAY, NOW)
    allowance.add_boost(("weekly",), 10, NOW + DAY, NOW)
    allowance.clear(("weekly",), NOW)

    again = Allowance.from_doc("u", allowance.to_doc())
    assert again == allowance
    again.prune(NOW + DAY)
    assert [r.kind for r in again.resets] == ["six_hour"] and not again.boosts
    assert Allowance.from_doc("u", None) == Allowance("u")
```

- [ ] **Step 2:** Run `pytest -q tests/test_usage_allowance_rules.py`. Expected: FAIL, module missing.
- [ ] **Step 3: Implement** `usage/allowance.py`

```python
"""An account's free resets, limit boosts and cleared times: the rules, with no storage.

Every time is naive UTC, and every method that depends on the time takes it.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

WINDOWS = ("six_hour", "weekly")
KINDS = {"six_hour": ("six_hour",), "weekly": ("weekly",), "both": WINDOWS}
MAX_RESETS = 100


class AllowanceError(ValueError):
    """A change is refused; the message is safe to show."""


class ResetNotFound(AllowanceError):
    def __init__(self) -> None:
        super().__init__("That reset is not available.")


class NothingToReset(AllowanceError):
    def __init__(self) -> None:
        super().__init__("There is nothing to reset yet.")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _text(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


@dataclass(frozen=True)
class Reset:
    id: str
    kind: str
    granted_at: datetime
    expires_at: datetime | None

    @property
    def covers(self) -> tuple[str, ...]:
        return KINDS[self.kind]

    def live(self, now: datetime) -> bool:
        return self.expires_at is None or self.expires_at > now


@dataclass(frozen=True)
class Boost:
    id: str
    windows: tuple[str, ...]
    percent: int
    granted_at: datetime
    ends_at: datetime


@dataclass
class Allowance:
    owner: str
    resets: list[Reset] = field(default_factory=list)
    boosts: list[Boost] = field(default_factory=list)
    cleared: dict[str, datetime | None] = field(default_factory=lambda: dict.fromkeys(WINDOWS))
    auto_use: bool = False

    @classmethod
    def from_doc(cls, owner: str, doc: dict[str, Any] | None) -> Allowance:
        if doc is None:
            return cls(owner)
        return cls(
            owner,
            [Reset(r["id"], r["kind"], _time(r["granted_at"]), _time(r["expires_at"])) for r in doc["resets"]],
            [Boost(b["id"], tuple(b["windows"]), b["percent"], _time(b["granted_at"]), _time(b["ends_at"]))
             for b in doc["boosts"]],
            {window: _time(doc["cleared"].get(window)) for window in WINDOWS},
            doc["auto_use"],
        )

    def to_doc(self) -> dict[str, Any]:
        return {
            "key": self.owner, "owner": self.owner, "auto_use": self.auto_use,
            "resets": [{**asdict(r), "granted_at": _text(r.granted_at), "expires_at": _text(r.expires_at)}
                       for r in self.resets],
            "boosts": [{**asdict(b), "windows": list(b.windows), "granted_at": _text(b.granted_at),
                        "ends_at": _text(b.ends_at)} for b in self.boosts],
            "cleared": {window: _text(at) for window, at in self.cleared.items()},
        }

    # --- reading -----------------------------------------------------------

    def live_resets(self, now: datetime) -> list[Reset]:
        """Soonest expiry first; resets without one come last, oldest first."""
        return sorted((r for r in self.resets if r.live(now)),
                      key=lambda r: (r.expires_at or datetime.max, r.granted_at))

    def live_boosts(self, now: datetime) -> list[Boost]:
        return [b for b in self.boosts if b.ends_at > now]

    def find(self, reset_id: str, now: datetime) -> Reset:
        for reset in self.live_resets(now):
            if reset.id == reset_id:
                return reset
        raise ResetNotFound()

    def boost(self, window: str, now: datetime) -> Boost | None:
        """The one that applies: the highest percent, and of equals the one ending last."""
        active = [b for b in self.live_boosts(now) if window in b.windows]
        return max(active, key=lambda b: (b.percent, b.ends_at), default=None)

    def limit(self, window: str, base: int, now: datetime) -> int:
        boost = self.boost(window, now)
        return base * (100 + boost.percent) // 100 if boost and base else base

    def plan(self, blocked: Iterable[str], now: datetime) -> tuple[Reset, ...]:
        """The resets that would unblock exactly these windows; empty when the account cannot be unblocked."""
        blocked = set(blocked)
        if not blocked:
            return ()
        live = self.live_resets(now)

        def first(kind: str) -> Reset | None:
            return next((r for r in live if r.kind == kind), None)

        both = first("both")
        if len(blocked) == 1:
            chosen = first(next(iter(blocked))) or both
            return (chosen,) if chosen else ()
        if both:
            return (both,)
        pair = (first("six_hour"), first("weekly"))
        return pair if all(pair) else ()

    # --- changing ----------------------------------------------------------

    def grant(self, kind: str, count: int, expires_at: datetime | None, now: datetime) -> None:
        if len(self.live_resets(now)) + count > MAX_RESETS:
            raise AllowanceError(f"An account holds at most {MAX_RESETS} unused resets.")
        self.resets += [Reset(_new_id("r"), kind, now, expires_at) for _ in range(count)]

    def add_boost(self, windows: Iterable[str], percent: int, ends_at: datetime, now: datetime) -> None:
        self.boosts.append(Boost(_new_id("b"), tuple(windows), percent, now, ends_at))

    def remove_reset(self, reset_id: str) -> None:
        kept = [r for r in self.resets if r.id != reset_id]
        if len(kept) == len(self.resets):
            raise ResetNotFound()
        self.resets = kept

    def remove_boost(self, boost_id: str) -> None:
        kept = [b for b in self.boosts if b.id != boost_id]
        if len(kept) == len(self.boosts):
            raise AllowanceError("That boost is not available.")
        self.boosts = kept

    def clear(self, windows: Iterable[str], now: datetime) -> None:
        for window in windows:
            self.cleared[window] = now

    def use(self, reset_id: str, now: datetime) -> Reset:
        reset = self.find(reset_id, now)
        self.clear(reset.covers, now)
        self.remove_reset(reset.id)
        return reset

    def prune(self, now: datetime) -> None:
        self.resets = [r for r in self.resets if r.live(now)]
        self.boosts = self.live_boosts(now)
```

- [ ] **Step 4:** Run `pytest -q tests/test_usage_allowance_rules.py`. Expected: PASS.

---

### Task 3: Storage, counting, and the user routes

**Files:** Create `usage/allowances.py`. Modify `schema/models.py`, `schema/catalog.py`, `usage/service.py`,
`usage/routes.py`. Test: `tests/test_usage_allowances.py`.

**Interfaces — Consumes:** Task 2. **Produces:**
`UsageService.windows(owner, allowance=None)`, `.overview(owner)`, `.check(owner)`, `.admission(owner) -> Admission(block, spend)`,
`.admit(owner) -> Admitted(block, notice)`, `.use_reset(owner, reset_id)`, `.set_auto_use(owner, enabled)`,
`.grant(owner, kind, count, expires_at)`, `.clear(owner, windows)`, `.boost(owner, windows, percent, ends_at)`,
`.remove_reset(owner, id)`, `.remove_boost(owner, id)`, `.allowance_list()`; `LimitBlock.resettable: bool`.

- [ ] **Step 1: Add failing tests** to `tests/test_usage_allowances.py`

```python
def service(db: FakeDbGateway, **limits) -> usage_service.UsageService:
    return usage_service.UsageService(db, UsageSettings(**limits), Pricing(PricingSettings()))


def test_a_reset_used_by_hand_clears_the_window_but_not_the_history(make_client, clock: Clock) -> None:
    client = make_client(usage=UsageSettings(six_hour_token_limit=100))
    run = client.portal.call
    usage = client.app.state.usage
    run(usage.grant, UID, "six_hour", 2, None)
    first, second = (r["id"] for r in mine(client)["resets"])
    assert client.post(f"/usage/resets/{first}/use").status_code == 409  # nothing used yet
    record(client, [row(150)])
    assert client.post("/usage/check").json()["block"]["resettable"] is True

    clock.now += timedelta(minutes=1)
    answer = client.post(f"/usage/resets/{first}/use")

    assert answer.status_code == 200 and answer.json()["six_hour"]["used"] == 0
    assert answer.json()["weekly"]["used"] == 150 and [r["id"] for r in answer.json()["resets"]] == [second]
    assert mine(client)["report"]["total_tokens"] == 150
    assert client.post("/usage/check").json() == {"block": None}
    assert client.post(f"/usage/resets/{first}/use").status_code == 404
    clock.now += timedelta(minutes=1)
    record(client, [row(10)], turn="t2")
    assert mine(client)["six_hour"]["used"] == 10


def test_the_auto_switch_is_saved(client: TestClient) -> None:
    assert mine(client)["auto_use"] is False
    assert client.put("/usage/auto-reset", json={"enabled": True}).json()["auto_use"] is True
    assert mine(client)["auto_use"] is True
    assert client.put("/usage/auto-reset", json={"enabled": "yes"}).status_code == 422


def test_a_boost_raises_the_limit_until_it_ends(make_client, clock: Clock) -> None:
    client = make_client(usage=UsageSettings(six_hour_token_limit=100, weekly_token_limit=0))
    client.portal.call(client.app.state.usage.boost, UID, ("six_hour", "weekly"), 50, NOW + timedelta(days=1))

    usage = mine(client)

    assert (usage["six_hour"]["limit"], usage["six_hour"]["base_limit"], usage["six_hour"]["boost"]["percent"]) == (150, 100, 50)
    assert usage["weekly"]["limit"] == 0 and usage["weekly"]["boost"] is None
    clock.now += timedelta(days=1)
    assert mine(client)["six_hour"]["limit"] == 100 and mine(client)["six_hour"]["boost"] is None


def test_two_blocked_questions_at_once_spend_one_reset(db_gateway: FakeDbGateway, clock: Clock) -> None:
    usage = service(db_gateway, six_hour_token_limit=100)

    async def scenario():
        await usage.record(UID, "t", "chat", None, [row(150)])
        await usage.grant(UID, "six_hour", 2, None)
        await usage.set_auto_use(UID, True)
        clock.now += timedelta(minutes=1)
        results = await asyncio.gather(usage.admit(UID), usage.admit(UID))
        return results, await usage.overview(UID)

    results, after = asyncio.run(scenario())

    assert [r.block for r in results] == [None, None]
    assert sorted(str(r.notice) for r in results) == ["A free 6-hour reset was used so this question could run.", "None"]
    assert len(after["resets"]) == 1


def test_without_the_switch_nothing_is_spent(db_gateway: FakeDbGateway, clock: Clock) -> None:
    usage = service(db_gateway, six_hour_token_limit=100)

    async def scenario():
        await usage.record(UID, "t", "chat", None, [row(150)])
        await usage.grant(UID, "six_hour", 1, None)
        return await usage.admit(UID), await usage.overview(UID)

    admitted, after = asyncio.run(scenario())

    assert admitted.block is not None and admitted.notice is None and len(after["resets"]) == 1


def test_a_deleted_account_loses_its_allowance(client: TestClient, db_gateway: FakeDbGateway) -> None:
    client.portal.call(client.app.state.usage.grant, UID, "both", 1, None)
    assert ("usage_allowances", UID) in db_gateway.records

    assert client.delete(f"/usage/accounts/{UID}").status_code == 204

    assert ("usage_allowances", UID) not in db_gateway.records
```

(The `db_gateway` fixture already exists in `tests/conftest.py`.)

- [ ] **Step 2:** Run `pytest -q tests/test_usage_allowances.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**

`schema/models.py`, after `UsageRecordDoc`:

```python
class UsageAllowanceDoc(Doc):
    """`usage_allowances`: one account's free resets, limit boosts, cleared times and automatic-use switch."""

    resets: list[dict[str, Any]]
    boosts: list[dict[str, Any]]
    cleared: dict[str, str | None]
    auto_use: bool
```

`schema/catalog.py`: import `UsageAllowanceDoc` and add after the `usage_records` line:

```python
    Collection("usage_allowances", "usage", "<owner uid>", UsageAllowanceDoc, "/usage/accounts/{uid}"),
```

Create `usage/allowances.py`:

```python
"""Where allowances are kept: one document per account in "usage_allowances".

Every change is a read, change and write under one lock per account, so one reset cannot be spent twice. That
relies on Stronghold running as one process, as the turn engine does.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from src.document_store import DocumentStore
from src.schema.models import UsageAllowanceDoc, checked
from src.usage.allowance import Allowance

COLLECTION = "usage_allowances"
_PAGE = 500


class AllowanceStore:
    def __init__(self, store: DocumentStore) -> None:
        self._store = store
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, owner: str) -> asyncio.Lock:
        return self._locks.setdefault(owner, asyncio.Lock())

    async def read(self, owner: str) -> Allowance:
        return Allowance.from_doc(owner, await self._store.get(COLLECTION, owner))

    async def all(self) -> list[Allowance]:
        docs: list[dict] = []
        while True:
            page = await self._store.query(COLLECTION, {}, limit=_PAGE, offset=len(docs))
            docs += page
            if len(page) < _PAGE:
                return [Allowance.from_doc(doc["owner"], doc) for doc in docs]

    @asynccontextmanager
    async def change(self, owner: str, now: datetime) -> AsyncIterator[Allowance]:
        """The account's allowance, saved when the block ends. An error inside it saves nothing."""
        async with self._lock(owner):
            allowance = await self.read(owner)
            yield allowance
            allowance.prune(now)
            await self._store.put(COLLECTION, owner, checked(UsageAllowanceDoc, allowance.to_doc()))

    async def delete(self, owner: str) -> None:
        async with self._lock(owner):
            await self._store.delete(COLLECTION, owner)
```

`usage/service.py`:

Imports:

```python
from src.usage.allowance import Allowance, NothingToReset, Reset
from src.usage.allowances import AllowanceStore
```

Constants and types (replace `LimitBlock` and `Window`):

```python
LABELS = {"six_hour": "6-hour", "weekly": "weekly"}


@dataclass(frozen=True)
class LimitBlock:
    reason: str
    reset_at: datetime
    resettable: bool = False  # an unused free reset could unblock the account


@dataclass(frozen=True)
class Window:
    used: int  # counted tokens
    limit: int  # effective; 0 = unlimited
    reset_at: datetime | None
    base_limit: int = 0
    boost: dict[str, Any] | None = None


@dataclass(frozen=True)
class Admission:
    block: LimitBlock | None  # None: the question may go on
    spend: tuple[Reset, ...] = ()  # automatic use is on and these would unblock it


@dataclass(frozen=True)
class Admitted:
    block: LimitBlock | None
    notice: str | None = None  # what was spent, to tell the user


def counted_tokens(row: dict[str, Any], weight: float) -> int:
    """A row's tokens as the limits count them: cached input only at `weight`."""
    total = row["total_tokens"]
    cached = min(row.get("cached_input_tokens") or 0, total)
    return total - math.floor(cached * (1 - weight))


def spent_notice(resets: tuple[Reset, ...]) -> str:
    if len(resets) == 2:
        return "Free 6-hour and weekly resets were used so this question could run."
    word = "6-hour and weekly" if resets[0].kind == "both" else LABELS[resets[0].kind]
    return f"A free {word} reset was used so this question could run."
```

In `__init__`:

```python
        self.allowances = AllowanceStore(store)
        self._admitting: dict[str, asyncio.Lock] = {}
```

Replace `_window`, `windows` and `check`:

```python
    def _window(self, rows: list[dict[str, Any]], name: str, span: timedelta, base: int,
                allowance: Allowance, now: datetime) -> Window:
        since, cleared = now - span, allowance.cleared[name]
        inside = [(datetime.fromisoformat(r["created_at"]), r) for r in rows]
        inside = [(at, r) for at, r in inside if at >= since and (cleared is None or at > cleared)]
        boost = allowance.boost(name, now) if base else None
        return Window(
            used=sum(counted_tokens(r, self._settings.cached_token_weight) for _, r in inside),
            limit=allowance.limit(name, base, now),
            reset_at=min(at for at, _ in inside) + span if inside else None,
            base_limit=base,
            boost={"percent": boost.percent, "ends_at": boost.ends_at} if boost else None,
        )

    async def windows(self, owner: str, allowance: Allowance | None = None) -> dict[str, Window]:
        now = utcnow()
        rows = await self._rows(owner, now - WEEK)
        allowance = allowance or await self.allowances.read(owner)
        s = self._settings
        return {
            "six_hour": self._window(rows, "six_hour", SIX_HOURS, s.six_hour_token_limit, allowance, now),
            "weekly": self._window(rows, "weekly", WEEK, s.weekly_token_limit, allowance, now),
        }

    async def overview(self, owner: str) -> dict[str, Any]:
        """The windows, unused resets and switch, as the account's own page shows them."""
        allowance = await self.allowances.read(owner)
        windows = await self.windows(owner, allowance)
        return {
            **{name: asdict(window) for name, window in windows.items()},
            "resets": [asdict(reset) for reset in allowance.live_resets(utcnow())],
            "auto_use": allowance.auto_use,
            "cached_token_weight": self._settings.cached_token_weight,
        }

    async def admission(self, owner: str) -> Admission:
        """Whether a question may go on. The tighter 6-hour window is named first. Changes nothing."""
        allowance = await self.allowances.read(owner)
        windows = await self.windows(owner, allowance)
        blocked = [name for name, w in windows.items() if w.limit and w.used >= w.limit and w.reset_at]
        if not blocked:
            return Admission(None)
        plan = allowance.plan(blocked, utcnow())
        block = LimitBlock(f"{LABELS[blocked[0]]} token limit reached", windows[blocked[0]].reset_at, bool(plan))
        return Admission(block, plan if allowance.auto_use else ())

    async def check(self, owner: str) -> LimitBlock | None:
        return (await self.admission(owner)).block

    async def admit(self, owner: str) -> Admitted:
        """`admission`, spending the account's resets when it asked for that. Saved before the question goes on."""
        async with self._admitting.setdefault(owner, asyncio.Lock()):
            admission = await self.admission(owner)
            if admission.block is None or not admission.spend:
                return Admitted(admission.block)
            now = utcnow()
            async with self.allowances.change(owner, now) as allowance:
                for reset in admission.spend:
                    allowance.use(reset.id, now)
            return Admitted((await self.admission(owner)).block, spent_notice(admission.spend))

    async def use_reset(self, owner: str, reset_id: str) -> None:
        async with self._admitting.setdefault(owner, asyncio.Lock()):
            now = utcnow()
            async with self.allowances.change(owner, now) as allowance:
                reset = allowance.find(reset_id, now)
                windows = await self.windows(owner, allowance)
                if not any(windows[name].used for name in reset.covers):
                    raise NothingToReset()
                allowance.use(reset_id, now)

    async def set_auto_use(self, owner: str, enabled: bool) -> None:
        async with self.allowances.change(owner, utcnow()) as allowance:
            allowance.auto_use = enabled

    async def grant(self, owner: str, kind: str, count: int, expires_at: datetime | None) -> None:
        now = utcnow()
        async with self.allowances.change(owner, now) as allowance:
            allowance.grant(kind, count, expires_at, now)

    async def clear(self, owner: str, windows: tuple[str, ...]) -> None:
        now = utcnow()
        async with self.allowances.change(owner, now) as allowance:
            allowance.clear(windows, now)

    async def boost(self, owner: str, windows: tuple[str, ...], percent: int, ends_at: datetime) -> None:
        now = utcnow()
        async with self.allowances.change(owner, now) as allowance:
            allowance.add_boost(windows, percent, ends_at, now)

    async def remove_reset(self, owner: str, reset_id: str) -> None:
        async with self.allowances.change(owner, utcnow()) as allowance:
            allowance.remove_reset(reset_id)

    async def remove_boost(self, owner: str, boost_id: str) -> None:
        async with self.allowances.change(owner, utcnow()) as allowance:
            allowance.remove_boost(boost_id)

    async def allowance_list(self) -> list[dict[str, Any]]:
        now = utcnow()
        return [{"uid": a.owner, "auto_use": a.auto_use,
                 "resets": [asdict(r) for r in a.live_resets(now)], "boosts": [asdict(b) for b in a.live_boosts(now)]}
                for a in await self.allowances.all()]
```

Change `from dataclasses import dataclass` to `from dataclasses import asdict, dataclass`. In `purge_owner`, first line:

```python
        await self.allowances.delete(owner)
```

`usage/routes.py`: import `StrictBool` from pydantic and
`from src.usage.allowance import NothingToReset, ResetNotFound`. In `my_usage`, replace the `windows` lines and the
returned dict with:

```python
    since = check_since(since)
    return {
        **await usage.overview(requester.uid),
        "report": await usage.report(requester.uid, days, since, group_by=group_by, agent=agent, provider=provider),
    }
```

Remove the now unused `asdict` import only if `check` no longer uses it (it still does). Add before `/records`:

```python
class AutoReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


@router.put("/auto-reset")
async def set_auto_reset(body: AutoReset, requester: Requester = Depends(current_requester),
                         usage: UsageService = Depends(get_usage)) -> dict[str, Any]:
    await usage.set_auto_use(requester.uid, body.enabled)
    return await usage.overview(requester.uid)


@router.post("/resets/{reset_id}/use")
async def use_reset(reset_id: Annotated[str, Path(pattern=r"^r_[A-Za-z0-9]{1,40}$")],
                    requester: Requester = Depends(current_requester),
                    usage: UsageService = Depends(get_usage)) -> dict[str, Any]:
    try:
        await usage.use_reset(requester.uid, reset_id)
    except ResetNotFound as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from error
    except NothingToReset as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    return await usage.overview(requester.uid)
```

- [ ] **Step 4:** Run
  `pytest -q tests/test_usage_allowances.py tests/test_usage_allowance_rules.py tests/test_usage.py tests/test_schema.py tests/test_usage_settings_admin.py tests/test_mcp_usage_tools.py`.
  Expected: PASS. If an old test compares the whole `/usage/check` block, add `"resettable": False` to its expectation.

---

### Task 4: Chat turns and triage questions spend a reset

**Files:** Modify `usage/limits.py`, `turns/engine.py`, `turns/routes.py`, `triage/routes.py`.
Tests: `tests/test_turns.py`, `tests/test_triage.py`.

**Interfaces — Consumes:** `usage.admission`, `usage.admit`. **Produces:** turn notice
`{"id": "usage-reset", "label": "", "error": "", "message": str}`; triage answer key `notice`.

- [ ] **Step 1: Add failing tests.**

`tests/test_turns.py`, after `test_the_usage_limit_blocks_a_new_turn`:

```python
def test_a_blocked_turn_spends_a_reset_when_the_account_asked_for_that(make_client, agent: TurnAgent) -> None:
    client = make_client(usage=UsageSettings(six_hour_token_limit=100))
    first = new_id()
    start(client, first)
    events(client, first)
    client.portal.call(client.app.state.usage.grant, IDENTITY["uid"], "six_hour", 1, None)

    blocked = start(client, new_id())
    assert blocked.status_code == 429 and "free reset" in blocked.json()["detail"]
    assert client.post(f"/turns/{first}/summarize").status_code == 429  # never spends

    client.put("/usage/auto-reset", json={"enabled": True})
    second = new_id()
    assert start(client, second).status_code == 202
    notices = [n for e in events(client, second) if e["type"] == "notice" for n in e["notices"]]
    assert [n["message"] for n in notices] == ["A free 6-hour reset was used so this question could run."]
    assert client.get("/usage").json()["resets"] == []
```

The summarize call needs the summarizer agent: add the `summarizer` fixture argument to the test's signature.

`tests/test_triage.py`, after `test_the_usage_limit_blocks_both_routes`:

```python
def test_a_blocked_triage_question_spends_a_reset(make_client, agent: FakeAgent, tmp_path: Path, monkeypatch) -> None:
    client = make_client(usage=UsageSettings(six_hour_token_limit=100))
    as_admin(client)
    run_agents(tmp_path)
    laya_answers(agent, monkeypatch, {"type": "noul", "noul": 0.9, "answer_confidence": 0.9, "uncertain": False})
    assert "notice" not in client.post(ASK, json=YES_NO).json()
    client.portal.call(client.app.state.usage.grant, uid_of("root"), "six_hour", 1, None)
    client.put("/usage/auto-reset", json={"enabled": True})
    assert client.post(TITLES, json={"descriptions": ["a", "b"]}).status_code == 429  # writing titles never spends

    asked = client.post(ASK, json=YES_NO)

    assert asked.status_code == 200
    assert asked.json()["notice"] == "A free 6-hour reset was used so this question could run."
```

- [ ] **Step 2:** Run `pytest -q tests/test_turns.py tests/test_triage.py -k "reset"`. Expected: FAIL.
- [ ] **Step 3: Implement.**

`usage/limits.py`, replace the `return`:

```python
    hint = " You have a free reset: use it from the usage ring." if block.resettable else ""
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"You've reached your {block.reason}. It frees up in about {wait}.{hint}",
        headers={"Retry-After": str(minutes * 60)},
    )
```

`turns/engine.py`, in `TurnOptions` after `private_skipped`:

```python
    # Other things to tell the user before the answer: {id, label, error, message}.
    notices: tuple[dict[str, str], ...] = ()
```

Replace the `private_skipped` publish in `_run` (one event, because the browser replaces its list):

```python
        notices = [*turn.options.private_skipped, *turn.options.notices]
        if notices:
            await self._publish(turn, {"type": "notice", "notices": [dict(n) for n in notices]})
```

In `TurnRegistry`, add above `start` and replace the two checks inside `start` with a call to it:

```python
    def ensure_capacity(self, owner: str, chat_id: str) -> None:
        """Raises when a turn for this chat could not start now."""
        if self.is_running(owner, chat_id):
            raise TurnConflict(chat_id)
        if len(self.running_chat_ids(owner)) >= self._max_running:
            raise TooManyTurns(owner)
```

`turns/routes.py`, `start_turn`: replace the first limit check with

```python
    try:
        admission = await usage.admission(who.uid)
    except DbGatewayError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Usage storage is unavailable") from error
    if admission.block is not None and not admission.spend:
        raise limit_reached(admission.block)
```

and inside the final `try:` block, before `options = TurnOptions(`:

```python
        turns.ensure_capacity(who.uid, chat_id)  # before spending: a reset is not used for a turn that cannot start
        notices: tuple[dict[str, str], ...] = ()
        if admission.block is not None:
            try:
                admitted = await usage.admit(who.uid)
            except DbGatewayError as error:
                raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Usage storage is unavailable") from error
            if admitted.block is not None:
                raise limit_reached(admitted.block)
            if admitted.notice:
                notices = ({"id": "usage-reset", "label": "", "error": "", "message": admitted.notice},)
```

and pass `notices=notices,` to `TurnOptions`.

`triage/routes.py`: in `ask`, replace `await _check(usage, who)` with

```python
    admitted = await usage.admit(who.uid)
    if admitted.block is not None:
        raise limit_reached(admitted.block)
```

and replace the final `return outcome.answer` with

```python
    return {**outcome.answer, "notice": admitted.notice} if admitted.notice else outcome.answer
```

- [ ] **Step 4:** Run `pytest -q tests/test_turns.py tests/test_triage.py tests/test_turn_extensions.py`. Expected: PASS.

---

### Task 5: Stronghold admin routes

**Files:** Create `usage/allowance_routes.py`. Modify `api.py`. Test: `tests/test_usage_allowances.py`.

**Interfaces — Produces:** routes under `/admin/usage-allowances` as the spec's table.

- [ ] **Step 1: Add failing tests**

```python
ADMIN = "/admin/usage-allowances"
LATER = "2099-01-01T00:00:00Z"


def test_an_administrator_sends_clears_boosts_and_removes(client: TestClient) -> None:
    record(client, [row(100)])
    sent = client.post(f"{ADMIN}/resets", json={"uids": [UID, "uid-bob", UID], "kind": "both", "count": 2, "expires_at": LATER})
    assert sent.json() == {"done": 2, "failed": []}
    assert client.post(f"{ADMIN}/boosts", json={"uids": [UID], "windows": ["weekly"], "percent": 50, "ends_at": LATER}).json()["done"] == 1
    assert client.post(f"{ADMIN}/clear", json={"uids": [UID], "windows": ["six_hour"]}).json()["done"] == 1

    usage = mine(client)
    assert (usage["six_hour"]["used"], usage["weekly"]["used"], len(usage["resets"])) == (0, 100, 2)

    listed = {a["uid"]: a for a in client.get(ADMIN).json()}
    assert len(listed["uid-bob"]["resets"]) == 2 and listed[UID]["boosts"][0]["percent"] == 50
    reset_id, boost_id = listed[UID]["resets"][0]["id"], listed[UID]["boosts"][0]["id"]
    assert client.delete(f"{ADMIN}/{UID}/resets/{reset_id}").status_code == 204
    assert client.delete(f"{ADMIN}/{UID}/boosts/{boost_id}").status_code == 204
    assert client.delete(f"{ADMIN}/{UID}/resets/{reset_id}").status_code == 404
    assert len(mine(client)["resets"]) == 1 and mine(client)["weekly"]["boost"] is None


def test_an_account_at_the_cap_is_reported_and_the_others_are_done(client: TestClient) -> None:
    for _ in range(5):
        client.post(f"{ADMIN}/resets", json={"uids": [UID], "kind": "weekly", "count": 20})

    answer = client.post(f"{ADMIN}/resets", json={"uids": [UID, "uid-bob"], "kind": "weekly", "count": 1}).json()

    assert answer == {"done": 1, "failed": [UID]}


@pytest.mark.parametrize("path, body", [
    ("resets", {"uids": [], "kind": "both", "count": 1}),
    ("resets", {"uids": ["a"], "kind": "monthly", "count": 1}),
    ("resets", {"uids": ["a"], "kind": "both", "count": 21}),
    ("resets", {"uids": ["a"], "kind": "both", "count": 1, "expires_at": "2000-01-01T00:00:00Z"}),
    ("clear", {"uids": ["a"], "windows": []}),
    ("boosts", {"uids": ["a"], "windows": ["weekly"], "percent": 0, "ends_at": LATER}),
    ("boosts", {"uids": ["a"], "windows": ["weekly"], "percent": 1001, "ends_at": LATER}),
    ("boosts", {"uids": ["a"], "windows": ["weekly"], "percent": 5, "ends_at": "2000-01-01T00:00:00Z"}),
    ("boosts", {"uids": ["has space"], "windows": ["weekly"], "percent": 5, "ends_at": LATER}),
])
def test_a_bad_admin_request_is_refused(client: TestClient, path: str, body: dict) -> None:
    assert client.post(f"{ADMIN}/{path}", json=body).status_code == 422
    assert client.get(ADMIN).json() == []
```

- [ ] **Step 2:** Run `pytest -q tests/test_usage_allowances.py -k admin`. Expected: FAIL (404).
- [ ] **Step 3: Implement** `usage/allowance_routes.py`

```python
"""/admin/usage-allowances: free resets, cleared usage and limit boosts for accounts. Portcullis serves them to
staff as /api/admin/usage-allowances (settings.manage) and names the accounts by uid."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from pydantic import BaseModel, ConfigDict, Field

from src.document_store import DbGatewayError
from src.usage.allowance import AllowanceError
from src.usage.routes import get_usage
from src.usage.service import UsageService, utcnow

router = APIRouter(prefix="/admin/usage-allowances", tags=["usage-allowances"])

Uid = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
UidPath = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
ItemPath = Annotated[str, Path(pattern=r"^[rb]_[A-Za-z0-9]{1,40}$")]
WindowName = Literal["six_hour", "weekly"]


class Recipients(BaseModel):
    model_config = ConfigDict(extra="forbid")

    uids: list[Uid] = Field(min_length=1, max_length=500)


class GrantBody(Recipients):
    kind: Literal["six_hour", "weekly", "both"]
    count: int = Field(ge=1, le=20)
    expires_at: datetime | None = None


class ClearBody(Recipients):
    windows: list[WindowName] = Field(min_length=1, max_length=2)


class BoostBody(ClearBody):
    percent: int = Field(ge=1, le=1000)
    ends_at: datetime


def _future(value: datetime, name: str) -> datetime:
    """`value` as naive UTC, refused unless it is still to come."""
    at = value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value
    if at <= utcnow():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{name} must be in the future")
    return at


async def _each(uids: list[str], apply: Callable[[str], Awaitable[None]]) -> dict[str, Any]:
    """`apply` to every account; one that fails does not stop the others."""
    done, failed = 0, []
    for uid in dict.fromkeys(uids):
        try:
            await apply(uid)
            done += 1
        except (AllowanceError, DbGatewayError):
            failed.append(uid)
    return {"done": done, "failed": failed}


@router.get("")
async def allowances(usage: UsageService = Depends(get_usage)) -> list[dict[str, Any]]:
    return await usage.allowance_list()


@router.post("/resets")
async def send_resets(body: GrantBody, usage: UsageService = Depends(get_usage)) -> dict[str, Any]:
    expires = _future(body.expires_at, "expires_at") if body.expires_at else None
    return await _each(body.uids, lambda uid: usage.grant(uid, body.kind, body.count, expires))


@router.post("/clear")
async def clear_usage(body: ClearBody, usage: UsageService = Depends(get_usage)) -> dict[str, Any]:
    windows = tuple(dict.fromkeys(body.windows))
    return await _each(body.uids, lambda uid: usage.clear(uid, windows))


@router.post("/boosts")
async def boost_limits(body: BoostBody, usage: UsageService = Depends(get_usage)) -> dict[str, Any]:
    ends, windows = _future(body.ends_at, "ends_at"), tuple(dict.fromkeys(body.windows))
    return await _each(body.uids, lambda uid: usage.boost(uid, windows, body.percent, ends))


async def _removed(remove: Awaitable[None]) -> Response:
    try:
        await remove
    except AllowanceError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{uid}/resets/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_reset(uid: UidPath, item_id: ItemPath, usage: UsageService = Depends(get_usage)) -> Response:
    return await _removed(usage.remove_reset(uid, item_id))


@router.delete("/{uid}/boosts/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_boost(uid: UidPath, item_id: ItemPath, usage: UsageService = Depends(get_usage)) -> Response:
    return await _removed(usage.remove_boost(uid, item_id))
```

`_future` reads `utcnow` from the service module; add `monkeypatch.setattr(allowance_routes, "utcnow", clock)` to the
`clock` fixture if a test needs the admin routes at a frozen time (the tests above use dates far in the future and
past, so they do not).

`api.py`: import `from src.usage import allowance_routes as usage_allowance_routes` beside `usage_settings_routes`, and
add `app.include_router(usage_allowance_routes.router)` after `app.include_router(usage_settings_routes.router)`.

- [ ] **Step 4:** Run `pytest -q tests/test_usage_allowances.py`. Expected: PASS.

---

### Task 6: Portcullis routes

**Files:** Modify `routes/usage.py`, `app.py`. Create `routes/usage_allowances.py`,
`tests/test_usage_allowances.py`.

**Interfaces — Produces:** `POST /api/usage/resets/{id}/use`, `PUT /api/usage/auto-reset`;
`GET|POST|DELETE /api/admin/usage-allowances...` with bodies `{"all": true}` or `{"account_ids": [...]}`; list items
`{account_id, username, auto_use, resets, boosts}`; posts answer `{"done": n, "failed": [username, ...]}`.

- [ ] **Step 1: Write failing tests** (`apps/portcullis/tests/test_usage_allowances.py`)

```python
"""/api/usage resets for the signed-in account, and /api/admin/usage-allowances for staff (settings.manage)."""

import json

import httpx
import pytest

from src.routes import usage_allowances
from src.services.log_service import LogWriter
from src.services.usage_rows import stored_rows
from tests.auth_helpers import requester
from tests.test_account_uid import uids
from tests.test_admin import login, make_member
from tests.test_registration import as_admin

BASE = "/api/admin/usage-allowances"


@pytest.fixture
def people(client, email):
    ids = {name: make_member(client, email, name) for name in ("alice", "bob")}
    as_admin(client)
    assert client.patch(f"/api/admin/accounts/{ids['bob']}", json={"is_active": False}).status_code == 200
    return ids


@pytest.fixture
def stronghold(upstream):
    """Records what reaches Stronghold; `answers` overrides the reply of a (method, path)."""
    upstream.usage = None
    seen, answers = [], {}

    def handler(request):
        body = json.loads(request.content) if request.content else None
        seen.append((request.method, request.url.path, body, requester(request)["sub"]))
        reply = answers.get((request.method, request.url.path))
        if reply is not None:
            return reply(body)
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json={"done": len(body["uids"]), "failed": []} if body and "uids" in body else {})

    upstream.handler = handler
    return type("Stronghold", (), {"seen": seen, "answers": answers,
                                   "calls": lambda self, prefix: [s for s in seen if s[1].startswith(prefix)]})()


def test_a_users_own_reset_calls_go_out_as_that_account(client, stronghold):
    as_admin(client)
    root = uids(client)["root"]

    assert client.post("/api/usage/resets/r_abc123/use", json={}).status_code == 200
    assert client.put("/api/usage/auto-reset", json={"enabled": True}).status_code == 200

    assert [(m, p, u) for m, p, _, u in stronghold.calls("/usage")] == [
        ("POST", "/usage/resets/r_abc123/use", root), ("PUT", "/usage/auto-reset", root)]
    assert client.post("/api/usage/resets/not-an-id/use", json={}).status_code == 422


@pytest.fixture
def logged(monkeypatch):
    """The action-log lines these routes write."""
    lines = []

    async def action(self, account, source, message):
        if source == "usage.allowances":
            lines.append(message)

    monkeypatch.setattr(LogWriter, "action", action)
    return lines


def test_all_users_means_the_enabled_accounts(client, people, stronghold, logged):
    answer = client.post(f"{BASE}/resets", json={"all": True, "kind": "both", "count": 2})

    assert answer.json() == {"done": 2, "failed": []}
    (_, path, body, _), = stronghold.calls("/admin/usage-allowances")
    assert path == "/admin/usage-allowances/resets"
    assert sorted(body["uids"]) == sorted([uids(client)["root"], uids(client)["alice"]])
    assert (body["kind"], body["count"], "all" in body) == ("both", 2, False)
    assert logged == ["Sent 2 free 6-hour and weekly reset(s) for 2 account(s) (all users)"]


def test_chosen_accounts_are_sent_as_uids_and_failures_come_back_as_names(client, people, stronghold):
    alice = uids(client)["alice"]
    stronghold.answers[("POST", "/admin/usage-allowances/clear")] = lambda body: httpx.Response(
        200, json={"done": 0, "failed": body["uids"]})

    answer = client.post(f"{BASE}/clear", json={"account_ids": [people["alice"]], "windows": ["weekly"]})

    assert answer.json() == {"done": 0, "failed": ["alice"]}
    assert stronghold.calls("/admin/usage-allowances")[0][2] == {"uids": [alice], "windows": ["weekly"]}


@pytest.mark.parametrize("body", [
    {"windows": ["weekly"]},
    {"all": True, "account_ids": [1], "windows": ["weekly"]},
    {"account_ids": [999999], "windows": ["weekly"]},
    {"account_ids": [], "windows": ["weekly"]},
])
def test_unclear_or_unknown_recipients_change_nothing(client, people, stronghold, body):
    assert client.post(f"{BASE}/clear", json=body).status_code == 422
    assert not stronghold.calls("/admin/usage-allowances")


def test_long_lists_go_in_groups_and_a_failed_group_is_reported(client, people, stronghold, monkeypatch):
    monkeypatch.setattr(usage_allowances, "GROUP", 1)
    replies = iter([httpx.Response(200, json={"done": 1, "failed": []}), httpx.Response(503, json={"detail": "down"})])
    stronghold.answers[("POST", "/admin/usage-allowances/boosts")] = lambda body: next(replies)

    answer = client.post(f"{BASE}/boosts", json={
        "account_ids": [people["alice"], people["bob"]], "windows": ["weekly"], "percent": 5, "ends_at": "2099-01-01T00:00:00Z"})

    assert answer.json()["done"] == 1 and len(answer.json()["failed"]) == 1


def test_the_list_names_accounts_and_removals_use_their_uid(client, people, stronghold):
    alice = uids(client)["alice"]
    entry = {"uid": alice, "auto_use": False, "resets": [], "boosts": []}
    stronghold.answers[("GET", "/admin/usage-allowances")] = lambda _: httpx.Response(
        200, json=[entry, {**entry, "uid": "gone"}])

    assert client.get(BASE).json() == [
        {"account_id": people["alice"], "username": "alice", "auto_use": False, "resets": [], "boosts": []}]
    assert client.delete(f"{BASE}/{people['alice']}/resets/r_abc").status_code == 204
    assert stronghold.calls("/admin/usage-allowances")[-1][1] == f"/admin/usage-allowances/{alice}/resets/r_abc"


def test_only_staff_with_settings_manage(client, people, stronghold):
    client.post("/api/auth/logout", json={})
    assert client.get(BASE).status_code == 401
    login(client, "alice")
    assert client.get(BASE).status_code == 403
    assert client.post(f"{BASE}/resets", json={"all": True, "kind": "both", "count": 1}).status_code == 403
    assert not stronghold.calls("/admin/usage-allowances")


def test_the_cached_count_is_copied():
    assert stored_rows({"agent_usage": [{"agent_id": "a", "total_tokens": 9, "cached_input_tokens": 4}]})[0]["cached_input_tokens"] == 4
```

- [ ] **Step 2:** Run `pytest -q tests/test_usage_allowances.py` in `apps/portcullis`. Expected: FAIL.
- [ ] **Step 3: Implement.**

`routes/usage.py`, after `my_usage_records`:

```python
@router.post("/api/usage/resets/{reset_id}/use")
async def use_reset(request: Request, reset_id: str = Path(pattern=r"^r_[A-Za-z0-9]{1,40}$"),
                    account: Account = Depends(require_chat),
                    stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/usage/resets/{reset_id}/use")


@router.put("/api/usage/auto-reset")
async def set_auto_reset(request: Request, account: Account = Depends(require_chat),
                         stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/usage/auto-reset")
```

Create `routes/usage_allowances.py`:

```python
"""/api/admin/usage-allowances: free usage resets, cleared usage and limit boosts for accounts (settings.manage).

Staff name accounts by id, or all enabled accounts; Stronghold only ever hears uids.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.deps import get_db_session, get_log_writer, get_stronghold, require_permission
from src.models import Account
from src.routes.stronghold import as_response
from src.services.log_service import LogWriter
from src.services.permissions import SETTINGS_MANAGE
from src.services.stronghold_forwarder import StrongholdForwarder, StrongholdUnavailable

router = APIRouter(prefix="/api/admin/usage-allowances", tags=["usage-allowances"])
require_manage = require_permission(SETTINGS_MANAGE)
GROUP = 500  # Stronghold's cap per request

AccountPath = Annotated[int, Path(gt=0)]
ItemPath = Annotated[str, Path(pattern=r"^[rb]_[A-Za-z0-9]{1,40}$")]
WindowName = Literal["six_hour", "weekly"]
WORDS = {"six_hour": "6-hour", "weekly": "weekly", "both": "6-hour and weekly"}


class Recipients(BaseModel):
    model_config = ConfigDict(extra="forbid")

    all: bool = False
    account_ids: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=10_000)

    @model_validator(mode="after")
    def one_way(self):
        if self.all == bool(self.account_ids):
            raise ValueError("Send all, or account_ids.")
        return self


class GrantBody(Recipients):
    kind: Literal["six_hour", "weekly", "both"]
    count: int = Field(ge=1, le=20)
    expires_at: datetime | None = None


class ClearBody(Recipients):
    windows: list[WindowName] = Field(min_length=1, max_length=2)


class BoostBody(ClearBody):
    percent: int = Field(ge=1, le=1000)
    ends_at: datetime


async def _recipients(session: AsyncSession, body: Recipients) -> dict[str, str]:
    """uid -> username of the accounts meant. Nothing is sent when one is unknown."""
    query = select(Account)
    query = query.where(Account.is_active.is_(True)) if body.all else query.where(Account.id.in_(body.account_ids))
    accounts = list(await session.scalars(query))
    if not body.all and len(accounts) != len(set(body.account_ids)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "An account does not exist.")
    return {account.uid: account.username for account in accounts}


async def _apply(path: str, body: Recipients, summary: str, admin: Account, session: AsyncSession,
                 stronghold: StrongholdForwarder, logs: LogWriter) -> Any:
    names = await _recipients(session, body)
    fields = body.model_dump(mode="json", exclude={"all", "account_ids"}, exclude_none=True)
    uids, done, failed = list(names), 0, []
    for start in range(0, len(uids), GROUP):
        try:
            answer = await stronghold.forward("POST", f"/admin/usage-allowances/{path}", admin,
                                              json={"uids": uids[start:start + GROUP], **fields})
        except StrongholdUnavailable:
            if start == 0:
                raise
            answer = None
        if answer is None or answer.status != 200:
            if start == 0:
                return as_response(answer)  # nothing was changed: pass Stronghold's own refusal on
            failed += uids[start:]
            break
        result = json.loads(answer.body)
        done += result["done"]
        failed += result["failed"]
    everyone = " (all users)" if body.all else ""
    await logs.action(admin, "usage.allowances", f"{summary} for {done} account(s){everyone}")
    return {"done": done, "failed": sorted(names[uid] for uid in failed)}


@router.get("")
async def allowances(admin: Account = Depends(require_manage), session: AsyncSession = Depends(get_db_session),
                     stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Any:
    answer = await stronghold.forward("GET", "/admin/usage-allowances", admin)
    if answer.status != 200:
        return as_response(answer)
    accounts = {account.uid: account for account in await session.scalars(select(Account))}
    rows = [
        {"account_id": accounts[e["uid"]].id, "username": accounts[e["uid"]].username,
         **{key: e[key] for key in ("auto_use", "resets", "boosts")}}
        for e in json.loads(answer.body) if e["uid"] in accounts
    ]
    return sorted(rows, key=lambda row: row["username"].lower())


@router.post("/resets")
async def send_resets(body: GrantBody, admin: Account = Depends(require_manage),
                      session: AsyncSession = Depends(get_db_session),
                      stronghold: StrongholdForwarder = Depends(get_stronghold),
                      logs: LogWriter = Depends(get_log_writer)) -> Any:
    until = f", expiring {body.expires_at.isoformat()}" if body.expires_at else ""
    summary = f"Sent {body.count} free {WORDS[body.kind]} reset(s){until}"
    return await _apply("resets", body, summary, admin, session, stronghold, logs)


@router.post("/clear")
async def clear_usage(body: ClearBody, admin: Account = Depends(require_manage),
                      session: AsyncSession = Depends(get_db_session),
                      stronghold: StrongholdForwarder = Depends(get_stronghold),
                      logs: LogWriter = Depends(get_log_writer)) -> Any:
    summary = f"Reset {' and '.join(WORDS[w] for w in body.windows)} usage"
    return await _apply("clear", body, summary, admin, session, stronghold, logs)


@router.post("/boosts")
async def boost_limits(body: BoostBody, admin: Account = Depends(require_manage),
                       session: AsyncSession = Depends(get_db_session),
                       stronghold: StrongholdForwarder = Depends(get_stronghold),
                       logs: LogWriter = Depends(get_log_writer)) -> Any:
    windows = " and ".join(WORDS[w] for w in body.windows)
    summary = f"Boosted {windows} limits by {body.percent}% until {body.ends_at.isoformat()}"
    return await _apply("boosts", body, summary, admin, session, stronghold, logs)


async def _remove(kind: str, account_id: int, item_id: str, admin: Account, session: AsyncSession,
                  stronghold: StrongholdForwarder, logs: LogWriter) -> Response:
    account = await session.get(Account, account_id)
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    answer = await stronghold.forward("DELETE", f"/admin/usage-allowances/{account.uid}/{kind}/{item_id}", admin)
    if answer.status < 300:
        what = "an unused reset" if kind == "resets" else "a limit boost"
        await logs.action(admin, "usage.allowances", f"Removed {what} of '{account.username}'")
    return as_response(answer)


@router.delete("/{account_id}/resets/{item_id}")
async def remove_reset(account_id: AccountPath, item_id: ItemPath, admin: Account = Depends(require_manage),
                       session: AsyncSession = Depends(get_db_session),
                       stronghold: StrongholdForwarder = Depends(get_stronghold),
                       logs: LogWriter = Depends(get_log_writer)) -> Response:
    return await _remove("resets", account_id, item_id, admin, session, stronghold, logs)


@router.delete("/{account_id}/boosts/{item_id}")
async def remove_boost(account_id: AccountPath, item_id: ItemPath, admin: Account = Depends(require_manage),
                       session: AsyncSession = Depends(get_db_session),
                       stronghold: StrongholdForwarder = Depends(get_stronghold),
                       logs: LogWriter = Depends(get_log_writer)) -> Response:
    return await _remove("boosts", account_id, item_id, admin, session, stronghold, logs)
```

`app.py`: add `usage_allowances,` to the routes import list beside `usage`, and
`app.include_router(usage_allowances.router)` before `app.include_router(usage.router)`.

- [ ] **Step 4:** Run `pytest -q tests/test_usage_allowances.py tests/test_usage_client.py tests/test_admin_usage.py`.
  Expected: PASS.

---

### Task 7: Docs and the one commit

- [ ] **Step 1:** In `apps/stronghold/README.md`, in its usage section (append one if it has none), add:

```markdown
Free resets, limit boosts and cached-token weighting: `src/usage/allowance.py` holds the rules and one
`usage_allowances` document per account holds the state. Administrators use `/admin/usage-allowances` through
Portcullis (`settings.manage`). A chat turn and a Triage Assistant question spend a reset when the account asked for it.
```

- [ ] **Step 2:** Commit everything once:

```bash
git add apps/stronghold apps/portcullis
git commit -m "feat(usage): free resets, limit boosts and cached-token weighting"
```

  End the commit message with the attribution line the session gives.

- [ ] **Step 3:** Report what changed, what was run and what was not. Do not publish unless asked.
