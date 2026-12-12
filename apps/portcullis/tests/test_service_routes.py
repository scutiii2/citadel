"""/api/admin/service-routes and the /api/svc/<slug>/ relay."""

import httpx

from tests.test_admin import login, make_member
from tests.test_registration import as_admin


def _upstream(client):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="hello", headers={"content-type": "text/plain", "set-cookie": "x=1"})

    client.app.state.svc_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return seen


def test_admin_edits_need_settings_manage_and_validate(client, email):
    assert client.get("/api/admin/service-routes").status_code == 401
    make_member(client, email, "alice")
    login(client, "alice")
    assert client.get("/api/admin/service-routes").status_code == 403
    admin = as_admin(client)
    bad = {"slug": "Open Code", "name": "x", "target": "http://h:1"}
    assert admin.post("/api/admin/service-routes", json=bad).status_code == 400
    assert admin.post("/api/admin/service-routes", json={**bad, "slug": "oc", "target": "http://h:1/path"}).status_code == 400


def test_relay_forwards_path_and_drops_cookies_and_gates_by_permission(client):
    admin = as_admin(client)
    seen = _upstream(client)
    made = admin.post("/api/admin/service-routes", json={"slug": "oc", "name": "OC", "target": "http://host:1"}).json()
    reply = admin.get("/api/svc/oc/a/b?q=1")
    assert (reply.status_code, reply.text) == (200, "hello")
    assert "set-cookie" not in reply.headers and "content-security-policy" not in reply.headers
    assert str(seen[0].url) == "http://host:1/a/b?q=1" and "cookie" not in seen[0].headers
    moved = admin.get("/api/svc/oc", follow_redirects=False)
    assert (moved.status_code, moved.headers["location"]) == (308, "oc/")
    admin.patch(f"/api/admin/service-routes/{made['id']}", json={"enabled": False})
    assert admin.get("/api/svc/oc/").status_code == 404
    admin.patch(f"/api/admin/service-routes/{made['id']}", json={"enabled": True, "permission": "logs.view"})
    assert admin.get("/api/svc/oc/").status_code == 200
    admin.patch(f"/api/admin/service-routes/{made['id']}", json={"permission": "nope.nope"})
    assert admin.get("/api/svc/missing/").status_code == 404


def test_a_service_that_does_not_answer_is_a_502_not_a_crash(client):
    admin = as_admin(client)

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    client.app.state.svc_client = httpx.AsyncClient(transport=httpx.MockTransport(refuse))
    admin.post("/api/admin/service-routes", json={"slug": "oc", "name": "OC", "target": "http://host:1"})
    reply = admin.get("/api/svc/oc/")
    assert reply.status_code == 502 and "OC did not answer" in reply.json()["detail"]


def test_fix_page_paths_rewrites_root_links_only_when_asked(client):
    admin = as_admin(client)
    page = '<script src="/assets/a.js"></script><a href="//cdn/x">c</a><img src="img/b.png"><a href="/s/oc/done">d</a>'
    client.app.state.svc_client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, text=page, headers={"content-type": "text/html; charset=utf-8"})))
    made = admin.post("/api/admin/service-routes", json={"slug": "oc", "name": "OC", "target": "http://host:1"}).json()
    assert admin.get("/api/svc/oc/").text == page
    admin.patch(f"/api/admin/service-routes/{made['id']}", json={"rewrite_paths": True})
    # Behind nginx: the prefix is /s/oc, protocol-relative, relative and already-prefixed links stay as they are.
    behind = admin.get("/api/svc/oc/", headers={"x-svc-prefix": "/s/"}).text
    assert behind == page.replace('"/assets', '"/s/oc/assets')
    assert admin.get("/api/svc/oc/").text == page.replace('"/assets', '"/api/svc/oc/assets').replace('"/s/oc/done', '"/api/svc/oc/s/oc/done')


def test_hashed_assets_are_cached_and_other_files_are_not(client):
    admin = as_admin(client)
    _upstream(client)
    admin.post("/api/admin/service-routes", json={"slug": "oc", "name": "OC", "target": "http://host:1"})
    assert "immutable" in admin.get("/api/svc/oc/assets/index-Cnl28a0M.js").headers["cache-control"]
    assert "cache-control" not in admin.get("/api/svc/oc/assets/logo.png").headers
