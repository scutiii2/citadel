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


def test_a_reset_removed_just_before_it_is_spent_blocks_the_question(
    db_gateway: FakeDbGateway, clock: Clock, monkeypatch: pytest.MonkeyPatch,
) -> None:
    usage = service(db_gateway, six_hour_token_limit=100)

    async def scenario():
        await usage.record(UID, "t", "chat", None, [row(150)])
        await usage.grant(UID, "six_hour", 1, None)
        await usage.set_auto_use(UID, True)
        clock.now += timedelta(minutes=1)
        real = usage.admission
        stale = [await real(UID)]
        await usage.remove_reset(UID, stale[0].spend[0].id)

        async def admission(owner: str):
            return stale.pop() if stale else await real(owner)

        monkeypatch.setattr(usage, "admission", admission)
        return await usage.admit(UID)

    admitted = asyncio.run(scenario())

    assert admitted.block is not None and admitted.notice is None


def test_a_deleted_account_loses_its_allowance(client: TestClient, db_gateway: FakeDbGateway) -> None:
    client.portal.call(client.app.state.usage.grant, UID, "both", 1, None)
    assert ("usage_allowances", UID) in db_gateway.records

    assert client.delete(f"/usage/accounts/{UID}").status_code == 204

    assert ("usage_allowances", UID) not in db_gateway.records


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
