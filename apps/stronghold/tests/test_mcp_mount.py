import json

from src.citadel_auth import ServiceAuth
from src.document_store import DbGatewayUnavailable
from tests.auth_helpers import identity
from tests.test_chats import A as CHAT, put


def test_the_mcp_route_needs_service_authentication(client):
    anonymous = type(client)(client.app)  # no service auth, no requester
    response = anonymous.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert response.status_code in (401, 403)


def test_other_routes_still_win_over_the_mount(client):
    assert client.get("/health").status_code == 200
    assert client.put("/health").status_code == 405


def test_the_server_offers_the_stack_brain_and_skill_tools(client):
    listed = __import__("asyncio").run(client.app.state.mcp.list_tools())
    assert {tool.name for tool in listed} == {
        "tool_stack_add", "tool_stack_list", "tool_stack_remove", "tool_stack_pin",
        "tool_brain_search", "tool_brain_read", "tool_brain_list", "tool_brain_write", "tool_brain_update", "tool_brain_propose",
        "tool_skill_search", "tool_skill_propose", "tool_skill_mark",
        "tool_ticket_createTicket", "tool_ticket_listMyTickets", "tool_ticket_getTicket",
        "tool_ticket_addComment", "tool_watch_search", "tool_watch_list", "tool_watch_get", "tool_watch_rate",
        "tool_watch_setStatus", "tool_watch_recommend", "tool_watch_stats", "tool_watch_remove", "tool_usage_summary", "tool_bard_speak", "tool_bard_listVoices",
        "tool_place_search", "tool_place_list", "tool_place_get", "tool_place_add", "tool_place_rate",
        "tool_place_setStatus", "tool_place_comment", "tool_place_remove",
    }
    assert all(tool.description for tool in listed)
    support = {tool.name: tool for tool in listed if tool.name.startswith(("tool_ticket_", "tool_usage_"))}
    assert {name for name, tool in support.items() if tool.annotations.readOnlyHint} == {
        "tool_ticket_listMyTickets", "tool_ticket_getTicket", "tool_usage_summary",
    }
    assert all(tool.meta.get("display_label") and tool.meta.get("keywords") for tool in support.values())
    write = next(tool for tool in listed if tool.name == "tool_brain_write")
    assert "Never save" in write.description
    propose = next(tool for tool in listed if tool.name == "tool_skill_propose")
    assert "NOT used until the user approves" in propose.description
    mark = next(tool for tool in listed if tool.name == "tool_skill_mark")
    fields = mark.inputSchema["properties"]
    assert fields["skill_id"]["minimum"] == 1
    assert fields["outcome"]["enum"] == ["success", "failure"]


MCP = "http://127.0.0.1:29650/mcp"
ACCEPT = "application/json, text/event-stream"
INIT = {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}}


def rpc(client, auth, method, params, *, headers=None, request_id=1):
    message = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        message["id"] = request_id
    return client.post(MCP, auth=auth, json=message, headers={
        "Accept": ACCEPT, "X-Citadel-Requester": "", **(headers or {}),
    })


def result(answer):
    if answer.headers["content-type"].startswith("application/json"):
        return answer.json()["result"]
    line = next(line for line in answer.text.splitlines() if line.startswith("data: "))
    return json.loads(line.removeprefix("data: "))["result"]


def test_signed_legion_calls_carry_verified_mcp_metadata(client, auth_stack, db_gateway, monkeypatch):
    assert put(client, CHAT).status_code == 200
    legion = ServiceAuth(auth_stack["legion"], "stronghold")
    started = rpc(client, legion, "initialize", INIT)
    assert started.status_code == 200
    headers = {"Mcp-Session-Id": started.headers["Mcp-Session-Id"]}
    assert rpc(client, legion, "notifications/initialized", {}, headers=headers, request_id=None).status_code == 202
    listed = rpc(client, legion, "tools/list", {}, headers=headers)
    tools = {tool["name"]: tool for tool in result(listed)["tools"]}
    assert all(tool["description"] for tool in tools.values())
    assert "Never save" in tools["tool_stack_add"]["description"]
    token = identity()["X-Citadel-Requester"]
    added = rpc(client, legion, "tools/call", {
        "name": "tool_stack_add", "arguments": {"text": "sample note"},
        "_meta": {"requester_token": token, "chat_id": CHAT},
    }, headers=headers)
    assert result(added)["structuredContent"]["ok"] is True
    assert client.get(f"/stack/{CHAT}").json()["used"] == 1

    malformed = rpc(client, legion, "tools/call", {
        "name": "tool_stack_add", "arguments": {"text": {"value": "sample malformed note"}},
        "_meta": {"requester_token": token, "chat_id": CHAT},
    }, headers=headers)
    assert result(malformed)["isError"] is True
    assert "sample malformed note" not in malformed.text

    async def unavailable(*args):
        raise DbGatewayUnavailable("sample storage error")

    monkeypatch.setattr(db_gateway, "get", unavailable)
    refused = rpc(client, legion, "tools/call", {
        "name": "tool_stack_list", "arguments": {},
        "_meta": {"requester_token": token, "chat_id": CHAT},
    }, headers=headers)
    failure = result(refused)
    assert failure["isError"] is True
    assert failure["content"][0]["text"] == "[1002] DEP_UNAVAILABLE treasury unavailable"
    assert client.get(f"/stack/{CHAT}").status_code == 503


def test_portcullis_cannot_initialize_the_mcp_transport(client):
    assert rpc(client, client.auth, "initialize", INIT).status_code == 403


def test_a_signed_legion_call_can_write_a_brain_note_without_a_chat(client, auth_stack):
    legion = ServiceAuth(auth_stack["legion"], "stronghold")
    started = rpc(client, legion, "initialize", INIT)
    assert started.status_code == 200
    headers = {"Mcp-Session-Id": started.headers["Mcp-Session-Id"]}
    assert rpc(client, legion, "notifications/initialized", {}, headers=headers, request_id=None).status_code == 202
    token = identity()["X-Citadel-Requester"]
    written = rpc(client, legion, "tools/call", {
        "name": "tool_brain_write",
        "arguments": {"title": "A preference", "body": "Prefers oatmeal.", "tags": ["food"]},
        "_meta": {"requester_token": token},
    }, headers=headers)
    payload = result(written)
    note = payload["structuredContent"]
    assert json.loads(payload["content"][0]["text"]) == note
    assert note["ok"] is True
    response = client.get("/brain/search", params={"q": "oatmeal"})
    assert response.status_code == 200
    assert [hit["id"] for hit in response.json()["results"]] == [note["file"]["id"]]

def test_signed_legion_proposes_in_an_owned_chat_without_creating_a_file(client, auth_stack):
    assert put(client, CHAT).status_code == 200
    legion = ServiceAuth(auth_stack["legion"], "stronghold")
    started = rpc(client, legion, "initialize", INIT)
    headers = {"Mcp-Session-Id": started.headers["Mcp-Session-Id"]}
    assert rpc(client, legion, "notifications/initialized", {}, headers=headers, request_id=None).status_code == 202
    item = client.post(f"/stack/{CHAT}/items", json={"text": "Prefers tea."}).json()
    token = identity()["X-Citadel-Requester"]
    arguments = {"title": "Tea", "body": "Prefers tea.", "item_ids": [item["id"]]}
    params = {"name": "tool_brain_propose", "arguments": arguments}
    wrong_chat = rpc(client, legion, "tools/call", {
        **params, "_meta": {"requester_token": token, "chat_id": "missing"},
    }, headers=headers)
    assert result(wrong_chat)["structuredContent"]["ok"] is False
    answer = rpc(client, legion, "tools/call", {
        **params, "_meta": {"requester_token": token, "chat_id": CHAT},
    }, headers=headers)
    made = result(answer)["structuredContent"]
    assert made["ok"] is True
    proposals = client.portal.call(client.app.state.brain_proposals.pending, "u-1")
    assert [row["id"] for row in proposals] == [made["proposal"]["id"]]
    assert client.get("/brain/files").json()["files"] == []


def test_ticket_and_usage_tools_use_the_signed_account_and_return_refusals(client, auth_stack, db_gateway, monkeypatch):
    legion = ServiceAuth(auth_stack["legion"], "stronghold")
    started = rpc(client, legion, "initialize", INIT)
    headers = {"Mcp-Session-Id": started.headers["Mcp-Session-Id"]}
    assert rpc(client, legion, "notifications/initialized", {}, headers=headers, request_id=None).status_code == 202
    ana = identity()["X-Citadel-Requester"]
    bob = identity("u-2", "bob", "bob@example.com")["X-Citadel-Requester"]

    def call(name, arguments, token=None):
        params = {"name": name, "arguments": arguments}
        if token is not None:
            params["_meta"] = {"requester_token": token}
        reply = result(rpc(client, legion, "tools/call", params, headers=headers))
        assert not reply.get("isError")
        return reply["structuredContent"]

    arguments = {"type": "bug", "title": "Can't sign in", "description": "The page timed out."}
    assert call("tool_ticket_createTicket", arguments)["ok"] is False
    made = call("tool_ticket_createTicket", arguments, ana)
    assert made["ok"] is True
    assert db_gateway.records["tickets", str(made["id"])]["owner"] == "u-1"
    assert call("tool_ticket_getTicket", {"ticket_id": made["id"]}, bob)["ok"] is False
    assert call("tool_ticket_getTicket", {"ticket_id": made["id"]}, ana)["ok"] is True
    assert call("tool_usage_summary", {"days": 0}, ana) == {"ok": False, "message": "Invalid tool call."}
    assert call("tool_usage_summary", {}, ana)["requests"] == 0

    async def down(*args, **kwargs):
        raise DbGatewayUnavailable("storage failure")

    monkeypatch.setattr(db_gateway, "query", down)
    refused = result(rpc(client, legion, "tools/call", {
        "name": "tool_ticket_listMyTickets", "arguments": {}, "_meta": {"requester_token": ana},
    }, headers=headers))
    assert refused["isError"] is True
    assert refused["content"][0]["text"] == "[1002] DEP_UNAVAILABLE treasury unavailable"
