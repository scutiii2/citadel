"""Deployment values edited at run time: stored in settings.db, used at once, secrets never shown."""

from __future__ import annotations

import dataclasses
import warnings
from pathlib import Path

import pytest
from starlette.applications import Starlette

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from src import config, environment_settings  # noqa: E402
from src.citadel_auth import settings_store  # noqa: E402
from src.environment_routes import install_environment_routes  # noqa: E402


@pytest.fixture
def live(tmp_path, monkeypatch):
    """A private Settings object, as the routes see it, with its own settings.db."""
    current = dataclasses.replace(config.Settings(), settings_db_path=tmp_path / "settings.db")
    monkeypatch.setattr(config, "settings", current)
    return current


@pytest.fixture
def client(live):
    app = Starlette()
    install_environment_routes(app)
    with TestClient(app) as test_client:
        yield test_client


def row(body: dict, field: str) -> dict:
    return next(item for item in body["settings"] if item["field"] == field)


def test_stored_values_win_over_the_defaults_and_bad_ones_are_skipped(tmp_path):
    path = tmp_path / "settings.db"
    settings_store.put(path, "environment", "firecrawl_local_url", "http://firecrawl:3002")
    settings_store.put(path, "environment", "workspace_dir", "/data/work")
    settings_store.put(path, "environment", "no_such_number", -1)
    settings_store.put(path, "environment", "no_such_setting", "x")

    result = environment_settings.overlay(config.Settings(), path)

    assert result.firecrawl_local_url == "http://firecrawl:3002"
    assert result.workspace_dir == Path("/data/work")


def test_a_change_is_saved_used_at_once_and_reset_puts_the_default_back(client, live):
    default = config.Settings().firecrawl_local_url

    saved = client.put("/admin/environment", json={"firecrawl_local_url": " http://firecrawl:3002 ", "workspace_dir": "/data/work"})

    assert saved.status_code == 200 and saved.json()["restart"] == []
    assert live.firecrawl_local_url == "http://firecrawl:3002" and live.workspace_dir == Path("/data/work")
    assert row(saved.json(), "firecrawl_local_url")["stored"] is True
    assert environment_settings.stored(live.settings_db_path)["firecrawl_local_url"] == "http://firecrawl:3002"

    reset = client.put("/admin/environment", json={"firecrawl_local_url": None})

    assert live.firecrawl_local_url == default and row(reset.json(), "firecrawl_local_url")["stored"] is False


def test_a_setting_read_once_is_reported_as_needing_a_restart(client):
    answer = client.put("/admin/environment", json={"db_gateway_instance": "example-instance", "firecrawl_local_url": "http://s:1"})

    assert answer.json()["restart"] == ["db_gateway_instance"]


def test_secrets_are_never_returned(client, live):
    answer = client.put("/admin/environment", json={"media_signing_key": "s3cret-key", "tavily_api_key": "k"})

    assert "s3cret-key" not in answer.text and "s3cret-key" not in client.get("/admin/environment").text
    assert row(answer.json(), "media_signing_key") == {
        **row(answer.json(), "media_signing_key"), "secret": True, "has_value": True, "stored": True}
    assert "value" not in row(answer.json(), "media_signing_key")
    assert live.media_signing_key == "s3cret-key"


@pytest.mark.parametrize("changes", [
    {"firecrawl_local_url": "ftp://x"},
    {"firecrawl_local_url": "http://user:pw@host"},
    {"workspace_dir": "  "},
    {"obsidian_timeout": 5},
    {"made_up": "x"},
    {},
])
def test_a_refused_change_saves_nothing(client, live, changes):
    before = live.firecrawl_local_url

    answer = client.put("/admin/environment", json={"db_gateway_instance": "example-instance", **changes} if changes else changes)

    assert answer.status_code == 400 and answer.json()["error"]
    assert live.firecrawl_local_url == before and live.db_gateway_instance == config.Settings().db_gateway_instance
    assert environment_settings.stored(live.settings_db_path) == {}


def test_the_body_must_be_an_object(client):
    assert client.put("/admin/environment", json=["a"]).status_code == 400
    assert client.put("/admin/environment", content=b"nope").status_code == 400


def test_email_settings_are_saved_checked_and_the_password_is_never_returned(client, live):
    assert client.get("/admin/email").json() == {"configured": False}

    saved = client.put("/admin/email", json={"smtp_server": "smtp.example.com", "smtp_port": 587,
                                             "from": "a@example.com", "password": "p4ss", "to": ["b@example.com"]})

    assert saved.status_code == 200 and "p4ss" not in saved.text
    assert saved.json() == {"configured": True, "smtp_server": "smtp.example.com", "smtp_port": 587, "security": "",
                            "from": "a@example.com", "to": ["b@example.com"], "allowed_recipient_domains": [],
                            "has_password": True}
    assert "p4ss" not in client.get("/admin/email").text
    changed = client.put("/admin/email", json={"password": None, "smtp_port": 465})
    assert changed.json()["has_password"] is False and changed.json()["smtp_port"] == 465


def test_a_bad_email_change_is_refused_with_the_reason_and_saves_nothing(client, live):
    client.put("/admin/email", json={"smtp_server": "smtp.example.com", "smtp_port": 587, "from": "a@example.com"})

    for bad in ({"smtp_port": "abc"}, {"security": "tls"}, {"from": None}, {"made_up": 1}):
        refused = client.put("/admin/email", json=bad)
        assert refused.status_code == 400 and refused.json()["error"]
    assert client.get("/admin/email").json()["smtp_port"] == 587
    assert client.put("/admin/email", json=[]).status_code == 400


def test_web_research_keys_are_editable_secrets_used_at_once(client, live):
    answer = client.put("/admin/environment", json={"tavily_api_key": "tvly-1", "firecrawl_api_key": "fc-1",
                                                    "firecrawl_local_url": "http://firecrawl:3002",
                                                    "firecrawl_local_token": "loc-1"})

    assert answer.json()["restart"] == [] and "tvly-1" not in answer.text and "fc-1" not in answer.text
    assert "loc-1" not in answer.text and live.firecrawl_local_token == "loc-1"
    assert row(answer.json(), "tavily_api_key")["has_value"] is True
    assert row(answer.json(), "firecrawl_local_url")["value"] == "http://firecrawl:3002"
    assert (live.tavily_api_key, live.firecrawl_api_key) == ("tvly-1", "fc-1")


@pytest.mark.parametrize("field", ["tavily_api_key", "firecrawl_api_key", "firecrawl_local_token"])
@pytest.mark.parametrize("pasted", ["root@host:/srv ➜ #", "two words", "line\nbreak", "clé"])
def test_pasted_text_is_refused_as_a_key_without_being_echoed(client, live, field, pasted):
    refused = client.put("/admin/environment", json={field: pasted})

    assert refused.status_code == 400 and "Paste only the key" in refused.json()["error"]
    assert pasted not in refused.json()["error"]
    assert environment_settings.stored(live.settings_db_path) == {}


def test_limits_start_at_the_defaults_and_a_change_keeps_the_rest(client, live):
    first = client.get("/admin/tuning").json()
    assert first["files"]["limits"]["max_file_mb"] == 100 and first["files"]["stored"] is False
    assert first["pdf_merger"]["limits"]["max_segments"] == 50
    assert first["media_downloader"]["limits"]["max_caller_downloads"] == 2

    saved = client.put("/admin/tuning/files", json={"file_ttl_hours": 12, "limits": {"max_file_mb": 250}})

    assert saved.status_code == 200 and saved.json()["applies"] == "next start"
    files = saved.json()["files"]
    assert (files["file_ttl_hours"], files["limits"]["max_file_mb"], files["limits"]["max_upload_mb"], files["stored"]) == (12, 250, 15, True)
    assert saved.json()["media_downloader"]["stored"] is False

    again = client.put("/admin/tuning/files", json={"limits": {"max_session_mb": 900}}).json()["files"]
    assert (again["file_ttl_hours"], again["limits"]["max_file_mb"], again["limits"]["max_session_mb"]) == (12, 250, 900)


def test_unusable_limits_are_refused_and_save_nothing(client, live):
    for name, bad in [
        ("pdf_merger", {"mcp_wait_seconds": 121}), ("files", {"file_ttl_hours": 0}),
        ("pdf_merger", {"limits": {"max_concurrent_merges": 0}}), ("pdf_merger", {"made_up": 1}),
        ("pdf_merger", {"limits": {"max_file_mb": 5}}), ("files", {"file_ttl_hours": "6"}), ("files", {}),
        ("media_downloader", {"limits": {"max_caller_downloads": 0}}), ("media_downloader", {"limits": {"max_caller_downloads": 1.5}}),
        ("media_downloader", {"mcp_wait_seconds": 5}), ("nothing", {"file_ttl_hours": 1}),
    ]:
        refused = client.put(f"/admin/tuning/{name}", json=bad)
        assert refused.status_code == 400 and refused.json()["error"], (name, bad)
    assert client.get("/admin/tuning").json()["files"]["stored"] is False
    assert client.put("/admin/tuning/pdf_merger", json=[1]).status_code == 400


def test_reset_puts_the_defaults_back(client, live):
    client.put("/admin/tuning/media_downloader", json={"limits": {"max_file_mb": 50}})

    reset = client.delete("/admin/tuning/media_downloader")

    assert reset.status_code == 200
    media = reset.json()["media_downloader"]
    assert media["limits"]["max_file_mb"] == 500 and media["stored"] is False
    assert client.delete("/admin/tuning/nothing").status_code == 400


def test_tool_approval_is_off_until_switched_and_only_takes_a_boolean(client):
    assert client.get("/admin/tool-approval").json() == {"force_tool_approval": False, "stored": False}

    on = client.put("/admin/tool-approval", json={"value": True})
    assert on.json() == {"force_tool_approval": True, "before": False}
    assert client.get("/admin/tool-approval").json() == {"force_tool_approval": True, "stored": True}

    for bad in ({"value": "yes"}, {"value": 1}, {}, [True]):
        assert client.put("/admin/tool-approval", json=bad).status_code == 400
    assert client.get("/admin/tool-approval").json() == {"force_tool_approval": True, "stored": True}
    assert client.put("/admin/tool-approval", json={"value": False}).json()["before"] is True
