"""/jobs: profile, searches, listings, summary and the JSearch key settings."""

import base64

from tests.helpers import login


def _search_body(**over):
    return {"name": "Python PH", "query": "python developer", "remote": None,
            "types": [], "interval_hours": 6, "enabled": True, **over}


def test_profile_save_suggests_and_is_private(client):
    login(client, "alice")
    saved = client.put("/jobs/profile", json={"resume_name": "cv.pdf",
                                              "resume_text": "Python and Django developer with Docker.",
                                              "skills": ["Python", "SQL"]})
    assert saved.status_code == 200
    body = saved.json()
    assert body["resume_name"] == "cv.pdf"
    assert {"python", "django", "docker"} <= set(body["suggested"])
    assert [s for s in body["skills"]] == ["python", "sql"]  # lower-cased on save
    assert "owner" not in body and "key" not in body
    assert client.get("/jobs/profile").json()["skills"] == ["python", "sql"]
    login(client, "bob")
    assert client.get("/jobs/profile").json()["resume_name"] == ""
    assert client.delete("/jobs/profile").status_code == 204


def test_resume_upload_extracts_text_and_suggests(client, tmp_path):
    login(client, "alice")
    content = b"Skills: python, fastapi, postgresql"
    answer = client.post("/jobs/profile/resume",
                         json={"filename": "cv.txt", "data": base64.b64encode(content).decode()})
    assert answer.status_code == 200
    body = answer.json()
    assert body["resume_name"] == "cv.txt"
    assert {"python", "fastapi", "postgresql"} <= set(body["suggested"])
    assert client.post("/jobs/profile/resume",
                       json={"filename": "cv.exe", "data": base64.b64encode(b"MZ...").decode()}).status_code == 422
    assert client.post("/jobs/profile/resume", json={"filename": "cv.txt", "data": "***"}).status_code == 400


def test_searches_limit_409_on_sixth(client):
    login(client, "alice")
    for i in range(5):
        made = client.post("/jobs/searches", json=_search_body(name=f"s{i}", query=f"q{i}"))
        assert made.status_code == 201
    assert client.post("/jobs/searches", json=_search_body(name="sixth")).status_code == 409
    assert client.post("/jobs/searches", json={"query": "no name"}).status_code == 422
    assert client.post("/jobs/searches", json={**_search_body(), "interval_hours": 7}).status_code == 422


def test_search_patch_409_on_stale_updated_at(client):
    login(client, "alice")
    search = client.post("/jobs/searches", json=_search_body()).json()
    url = f"/jobs/searches/{search['id']}"
    stale = client.patch(url, json={"updated_at": "2000-01-01T00:00:00+00:00", "name": "New"})
    assert stale.status_code == 409
    good = client.patch(url, json={"updated_at": search["updated_at"], "name": "New", "enabled": False})
    assert good.json()["name"] == "New" and good.json()["enabled"] is False
    assert client.delete(url).status_code == 204
    assert client.patch(url, json={"updated_at": search["updated_at"], "name": "x"}).status_code == 404


def test_listing_flow_state_and_409(client):
    login(client, "alice")
    search = client.post("/jobs/searches", json=_search_body()).json()
    fake = client.app.state.jobs_client
    from src.jobs.rules import job_key

    async def rows(query, *, remote, types):
        return [{"title": "Python Dev", "company": "Acme", "location": "Makati",
                 "url": "https://x.test/1", "publisher": "P", "posted_at": "",
                 "description": "python", "salary": "PHP 30,000", "remote": False, "types": ["CONTRACTOR"]}]

    fake.search = rows
    ran = client.post(f"/jobs/searches/{search['id']}/run")
    assert ran.status_code == 200 and ran.json()["new"] == 1
    job_id = job_key("Python Dev", "Acme", "Makati")
    listings = client.get("/jobs/listings").json()
    assert listings[0]["id"] == job_id and listings[0]["state"] == "new"
    url = f"/jobs/listings/{job_id}"
    opened = client.patch(url, json={"updated_at": listings[0]["updated_at"], "state": "seen"})
    assert opened.json()["state"] == "seen"
    assert client.patch(url, json={"updated_at": listings[0]["updated_at"], "state": "saved"}).status_code == 409
    labelled = client.patch(url, json={"updated_at": opened.json()["updated_at"], "employment": "full_time"})
    assert labelled.json()["employment_by"] == "manual"
    assert client.get("/jobs/listings", params={"state": "seen"}).json()[0]["id"] == job_id
    saved = client.patch(url, json={"updated_at": labelled.json()["updated_at"], "state": "saved"})
    assert saved.json()["state"] == "saved"
    assert client.get("/jobs/listings", params={"state": "saved"}).json()[0]["id"] == job_id
    assert client.post("/jobs/listings/seen").json()["marked"] == 0


def test_summary_shows_new_used_limit(client):
    login(client, "alice")
    summary = client.get("/jobs/summary")
    assert summary.status_code == 200
    body = summary.json()
    assert body["new"] == 0 and body["used"] == 0 and body["limit"] == 150
    assert body["last_run"] == ""


def test_purge_route_empties_account(client, db_gateway):
    login(client, "alice")
    client.post("/jobs/searches", json=_search_body())
    assert client.delete("/jobs/accounts/uid-alice").status_code == 204
    assert not [key for key in db_gateway.records if key[0].startswith("job_")]


def test_the_key_is_write_only_and_test_reports_errors(client):
    assert client.get("/admin/jobs-settings").json() == {"key_set": False, "limit": 150, "used": 0}
    saved = client.put("/admin/jobs-settings", json={"key": "rapid-key", "limit": 42})
    assert saved.json()["key_set"] is True and saved.json()["limit"] == 42
    assert "rapid-key" not in client.get("/admin/jobs-settings").text
    assert b"rapid-key" not in (client.app.state.settings.data_dir / "settings.db").read_bytes()
    tested = client.post("/admin/jobs-settings/test")
    assert tested.status_code == 200
    client.put("/admin/jobs-settings", json={"key": ""})
    assert client.post("/admin/jobs-settings/test").json() == {"ok": False, "message": "No JSearch key is saved."}
