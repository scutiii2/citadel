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
