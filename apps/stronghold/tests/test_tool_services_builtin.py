"""The built-in Bard, Scribe and Lens: used while nothing is saved, never stored."""

from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from src.tool_services import client as client_module
from src.tool_services.client import ToolServices
from src.tool_services.store import ToolStore, ready_status, view


@pytest.fixture
def builtin(tmp_path, monkeypatch):
    token_file = tmp_path / "token"
    monkeypatch.setenv("STRONGHOLD_BARD_URL", "http://bard:29400")
    monkeypatch.setenv("STRONGHOLD_BARD_TOKEN_FILE", str(token_file))
    return ToolStore(tmp_path / "settings.db"), token_file


def test_it_is_ready_once_the_tool_wrote_its_token_and_the_view_hides_it(builtin):
    store, token_file = builtin
    assert ready_status("bard", store.get("bard"))["ready"] is False
    token_file.write_text("shared-secret")
    record = store.get("bard")
    assert ready_status("bard", record) == {"ready": True, "reason": None}
    shown = view("bard", record, lambda _: None)
    assert shown["builtin"] is True and shown["has_token"] is True
    assert shown["origins"] == [{"origin_id": "builtin:bard", "origin": "http://bard:29400", "has_override": False}]
    assert "shared-secret" not in str(shown)


def test_saving_never_stores_it_saved_addresses_replace_it_and_off_stays_off(builtin):
    store, token_file = builtin
    token_file.write_text("shared-secret")
    store.put("bard", {**store.get("bard"), "enabled": False})
    assert "shared-secret" not in str(store.get("bard") | {"builtin_token": ""})
    assert ready_status("bard", store.get("bard"))["reason"] == "Bard is disabled in Stronghold Admin."
    store.put("bard", {**store.get("bard"), "enabled": True, "token": "mine", "origins": [{"origin_id": "o1"}]})
    saved = store.get("bard")
    assert saved["origins"] == [{"origin_id": "o1"}] and "builtin" not in saved
    store.clear("bard")
    assert store.get("bard")["builtin"] is True


async def test_calls_use_the_built_in_address_and_token_and_report_missing_setup(builtin, monkeypatch):
    store, token_file = builtin
    token_file.write_text("shared-secret")
    monkeypatch.setattr(client_module, "current_requester",
                        lambda: SimpleNamespace(uid="u-1", username="ana", email="ana@example.com"))
    seen = []
    replies = [httpx.Response(200, json={"file_id": "a" * 32, "duration_s": 1.0, "voice": "v"}),
               httpx.Response(403, json={"error": "Admin setup is required"})]

    def handler(request):
        seen.append((str(request.url), request.headers["x-internal-token"]))
        return replies.pop(0)

    def no_treasury(origin_id):
        raise AssertionError("a built-in origin must not be resolved through Treasury")

    services = ToolServices(store, httpx.AsyncClient(transport=httpx.MockTransport(handler)), no_treasury)
    await services.call("POST", "/connections/bard/speak", {"text": "hi"})
    assert seen == [("http://bard:29400/api/speak", "shared-secret")]
    with pytest.raises(HTTPException) as error:
        await services.call("POST", "/connections/bard/speak", {"text": "hi"})
    assert error.value.detail == "Set the admin password on the Bard admin page."
