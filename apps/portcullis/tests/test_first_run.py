"""First-run setup, the closed routes before it, and the offline password reset."""

from __future__ import annotations

import asyncio

from src.run import reset_password
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, make_settings

BODY = {"username": "root", "email": "root@example.com", "password": "first-admin-password"}


def login(client, password: str):
    return client.post("/api/auth/login", json={"username": "root", "password": password})


def test_everything_is_closed_until_the_logged_code_is_used(client_factory, capsys) -> None:
    client = client_factory(setup=False)
    code = capsys.readouterr().out.split("setup code: ")[1].split()[0]

    assert client.get("/api/auth/setup").json() == {"required": True}
    assert client.get("/api/health").status_code == 200
    assert login(client, BODY["password"]).status_code == 503
    assert client.post("/api/auth/register", json={}).status_code == 503
    assert client.post("/api/auth/setup", json={**BODY, "code": "wrong"}).status_code == 403
    invalid = client.post("/api/auth/setup", json={**BODY, "password": "zz9-pw", "code": code})
    assert invalid.status_code == 422 and "zz9-pw" not in invalid.text and code not in invalid.text

    assert client.post("/api/auth/setup", json={**BODY, "code": code}).status_code == 204
    assert client.post("/api/auth/setup", json={**BODY, "username": "two", "code": code}).status_code == 409
    assert client.get("/api/auth/setup").json() == {"required": False}
    assert login(client, BODY["password"]).status_code == 200
    assert client.get("/api/admin/permissions").status_code == 200


def test_reset_password_replaces_the_password_and_ends_sessions(client_factory, tmp_path) -> None:
    client = client_factory()
    assert login(client, ADMIN_PASSWORD).status_code == 200

    assert asyncio.run(reset_password(make_settings(tmp_path), "another-password-1")) == ADMIN_USERNAME

    assert client.get("/api/auth/me").status_code == 401
    assert login(client, ADMIN_PASSWORD).status_code == 401
    assert login(client, "another-password-1").status_code == 200


def test_a_restart_keeps_the_password(client_factory) -> None:
    client_factory()
    restarted = client_factory(admin_password="a brand new password")

    assert login(restarted, ADMIN_PASSWORD).status_code == 200
