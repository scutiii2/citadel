"""/api/jobs: Portcullis checks login and chat.use, passes to Stronghold.
Admin settings under /api/admin/stronghold-jobs-settings need settings.manage."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.auth_helpers import requester
from tests.conftest import FakeEmailSender, FakeUpstream
from tests.test_account_uid import uids
from tests.test_admin import login, make_member
from tests.test_permission_split import limited_account
from tests.test_registration import as_admin

SEARCH_ID = "b" * 32
JOB_ID = "c" * 32


def jobs_stronghold(request: httpx.Request) -> httpx.Response:
    """Fake Stronghold that records requests and returns success."""
    if request.url.path == "/jobs/listings":
        return httpx.Response(200, json=[{"id": JOB_ID, "title": "Python Developer", "state": "new"}])
    if request.url.path == "/jobs/searches":
        if request.method == "GET":
            return httpx.Response(200, json=[{"id": SEARCH_ID, "name": "python", "enabled": True}])
        return httpx.Response(201, json={"id": SEARCH_ID, "name": "python"})
    if request.url.path == "/jobs/summary":
        return httpx.Response(200, json={"new": 2, "last_run": None, "used": 3, "limit": 150})
    if request.url.path == "/jobs/resume/structure":
        return httpx.Response(200, json={"resume": {"name": "Test"}, "truncated": False})
    if request.url.path == "/jobs/resume/improve":
        return httpx.Response(200, json={"changes": []})
    return httpx.Response(200, json={})


@pytest.fixture
def served(upstream: FakeUpstream) -> FakeUpstream:
    upstream.handler = jobs_stronghold
    return upstream


def test_logged_out_gets_401(client: TestClient) -> None:
    assert client.get("/api/jobs/listings").status_code == 401
    assert client.get("/api/jobs/searches").status_code == 401
    assert client.get("/api/jobs/profile").status_code == 401


def test_account_without_chat_use_gets_403(client: TestClient, email: FakeEmailSender) -> None:
    limited_account(client, email)  # no permissions at all
    assert client.get("/api/jobs/listings").status_code == 403
    assert client.get("/api/jobs/searches").status_code == 403
    assert client.post("/api/jobs/resume/structure", json={"text": "test"}).status_code == 403
    assert client.post("/api/jobs/resume/improve", json={"resume": {}}).status_code == 403


def test_listings_reach_the_fake_stronghold_with_the_requester(client: TestClient, served) -> None:
    as_admin(client)
    uid = uids(client)["root"]
    served.requests.clear()

    response = client.get("/api/jobs/listings", params={"state": "new", "min_match": "60"})

    assert response.status_code == 200
    assert response.json() == [{"id": JOB_ID, "title": "Python Developer", "state": "new"}]
    call = served.requests[0]
    assert call.url.path == "/jobs/listings"
    assert dict(call.url.params) == {"state": "new", "min_match": "60"}
    assert requester(call)["sub"] == uid


def test_resume_structure_route_passes_on_with_requester(client: TestClient, served) -> None:
    as_admin(client)
    uid = uids(client)["root"]
    served.requests.clear()

    response = client.post("/api/jobs/resume/structure", json={"text": "test resume"})

    assert response.status_code == 200
    assert response.json() == {"resume": {"name": "Test"}, "truncated": False}
    call = served.requests[0]
    assert call.url.path == "/jobs/resume/structure"
    assert requester(call)["sub"] == uid


def test_every_spec_route_is_passed_on(client: TestClient, served) -> None:
    as_admin(client)
    served.requests.clear()
    routes = [
        ("GET", "/jobs/profile"), ("PUT", "/jobs/profile"), ("DELETE", "/jobs/profile"),
        ("POST", "/jobs/profile/resume"),
        ("POST", "/jobs/resume/structure"),
        ("POST", "/jobs/resume/improve"),
        ("GET", "/jobs/searches"), ("POST", "/jobs/searches"),
        ("PATCH", f"/jobs/searches/{SEARCH_ID}"), ("DELETE", f"/jobs/searches/{SEARCH_ID}"),
        ("POST", f"/jobs/searches/{SEARCH_ID}/run"),
        ("GET", "/jobs/listings"), ("POST", "/jobs/listings/seen"),
        ("PATCH", f"/jobs/listings/{JOB_ID}"),
        ("POST", "/jobs/classify"), ("GET", "/jobs/summary"),
    ]
    for method, path in routes:
        response = client.request(method, f"/api{path}", json={})
        assert response.status_code in (200, 201), (method, path, response.status_code)
    assert [(r.method, r.url.path) for r in served.requests] == routes


def test_search_and_job_id_patterns_validated(client: TestClient, served) -> None:
    as_admin(client)
    # Invalid: too short, non-hex
    assert client.patch("/api/jobs/searches/abc", json={}).status_code == 422
    assert client.patch(f"/api/jobs/searches/{'g' * 32}", json={}).status_code == 422
    assert client.patch(f"/api/jobs/listings/{'g' * 32}", json={}).status_code == 422
    served.requests.clear()
    # Valid ids reach Stronghold
    assert client.patch(f"/api/jobs/searches/{SEARCH_ID}", json={"enabled": False}).status_code == 200
    assert client.patch(f"/api/jobs/listings/{JOB_ID}", json={"state": "seen"}).status_code == 200
    assert [r.url.path for r in served.requests] == [f"/jobs/searches/{SEARCH_ID}", f"/jobs/listings/{JOB_ID}"]


def test_purge_route_not_reachable(client: TestClient, served) -> None:
    as_admin(client)
    served.requests.clear()

    assert client.delete("/api/jobs/accounts/x").status_code in (404, 405, 422)
    assert client.delete("/api/jobs/accounts/u-1").status_code in (404, 405, 422)
    assert served.requests == []


def test_deleting_an_account_purges_its_jobs_data(client: TestClient, email: FakeEmailSender, upstream: FakeUpstream) -> None:
    alice = make_member(client, email, "alice")
    as_admin(client)
    uid = uids(client)["alice"]
    upstream.requests.clear()

    assert client.delete(f"/api/admin/accounts/{alice}").status_code == 204
    assert [r.method for r in upstream.requests if r.url.path == f"/jobs/accounts/{uid}"] == ["DELETE"]


def test_jobs_settings_need_settings_manage(client: TestClient, served, email: FakeEmailSender) -> None:
    limited_account(client, email)  # no permissions at all
    assert client.get("/api/admin/stronghold-jobs-settings").status_code == 403
    as_admin(client)
    assert client.get("/api/admin/stronghold-jobs-settings").status_code == 200
    assert served.requests[-1].url.path == "/admin/jobs-settings"
    assert client.put("/api/admin/stronghold-jobs-settings", json={"limit": 100}).status_code == 200
    assert served.requests[-1].url.path == "/admin/jobs-settings"
    assert json.loads(served.requests[-1].content) == {"limit": 100}
    assert client.post("/api/admin/stronghold-jobs-settings/test", json={}).status_code == 200
    assert served.requests[-1].url.path == "/admin/jobs-settings/test"
