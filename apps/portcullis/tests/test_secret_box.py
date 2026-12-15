"""secret_box.py: the key file and the encryption of header maps."""

from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from src.services.secret_box import SecretBox, SecretBoxError, ensure_secrets_key
from tests.conftest import make_settings


def key() -> str:
    return Fernet.generate_key().decode("ascii")


def test_round_trip_and_the_token_hides_the_values():
    box = SecretBox(key())

    token = box.encrypt_map({"X-Api-Key": "s3cret-value", "Authorization": "Bearer t0ken"})

    assert "s3cret-value" not in token and "t0ken" not in token
    assert box.decrypt_map(token) == {"X-Api-Key": "s3cret-value", "Authorization": "Bearer t0ken"}


def test_a_token_made_with_another_key_cannot_be_read():
    token = SecretBox(key()).encrypt_map({"A": "b"})

    with pytest.raises(SecretBoxError):
        SecretBox(key()).decrypt_map(token)


def test_garbage_cannot_be_read():
    with pytest.raises(SecretBoxError):
        SecretBox(key()).decrypt_map("not a token")


def test_an_invalid_key_is_refused_with_a_clear_message():
    with pytest.raises(SecretBoxError, match="ember-secrets.key"):
        SecretBox("short")


def test_a_missing_key_is_generated_once(tmp_path: Path):
    path = tmp_path / "data" / "ember-secrets.key"

    first = ensure_secrets_key(path)

    assert ensure_secrets_key(path) == first
    assert not list(path.parent.glob(".key-tmp-*"))  # no temporary file left behind
    SecretBox(first)  # a usable key


def test_an_existing_key_is_kept(tmp_path: Path):
    path = tmp_path / "ember-secrets.key"
    mine = key()
    path.write_text(mine + "\n", encoding="ascii")

    assert ensure_secrets_key(path) == mine
    assert path.read_text(encoding="ascii") == mine + "\n"


def test_starting_the_app_creates_the_key_and_a_box(tmp_path: Path, client: TestClient):
    assert list(tmp_path.rglob("ember-secrets.key"))
    assert isinstance(client.app.state.secret_box, SecretBox)


def test_an_invalid_key_file_stops_startup(tmp_path: Path, client_factory):
    directory = make_settings(tmp_path).database_path.parent
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "ember-secrets.key").write_text("not-a-key", encoding="ascii")

    with pytest.raises(SecretBoxError):
        client_factory()
