"""Chat file holds: which files a transcript keeps, the queue of calls to Armory and the task that sends them."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from src.chats.armory_holds import ArmoryHolds, HoldNotAccepted, HoldRefused, HoldsUnreachable
from src.chats.file_holds import ChatFileHolds
from src.chats.file_refs import file_ids
from src.chats.hold_sender import HoldSender
from src.chats.store import ChatStore
from src.shares.store import ShareStore

F1, F2, F3 = ("f_" + letter * 32 for letter in "abc")


def with_file(file_id: str = F1) -> list[dict]:
    return [{"role": "user", "content": f"[File file_id: {file_id} | table]"}, {"role": "assistant", "content": "ok"}]


def chat_store(db_gateway):
    holds = ChatFileHolds(db_gateway)
    return ChatStore(db_gateway, ShareStore(db_gateway), holds), holds


async def queued(holds) -> list[tuple]:
    return sorted((doc["op"], doc["chat_id"] or "", doc["file_ids"]) for doc in await holds.pending())


def test_file_ids_come_from_text_arguments_and_results_but_not_from_listings():
    messages = [
        {"role": "user", "content": f"see\n{F1}"},
        {"role": "assistant", "content": "done", "steps": [
            {"tool": "main__tool_tables_rows", "arguments": {"table_id": F2}, "result": "ok"},
            {"tool": "main__tool_files_list", "arguments": {}, "result": json.dumps({"files": [{"file_id": F3}]})},
        ]},
    ]

    assert file_ids(messages) == [F1, F2]


async def test_saving_queues_a_hold_and_removing_the_chat_queues_a_release(db_gateway):
    chats, holds = chat_store(db_gateway)
    await chats.put("u-1", "chat-0001", "T", None, with_file())
    assert await queued(holds) == [("hold", "chat-0001", [F1])]

    await chats.replace_messages("u-1", "chat-0001", with_file() + with_file(F2))
    assert await queued(holds) == [("hold", "chat-0001", [F1, F2])]

    await chats.replace_messages("u-1", "chat-0001", [])  # the hold stays when the message goes
    await chats.delete("u-1", "chat-0001")
    assert await queued(holds) == [("release", "chat-0001", [])]


async def test_a_chat_without_files_queues_nothing(db_gateway):
    chats, holds = chat_store(db_gateway)
    await chats.put("u-1", "chat-0001", "T", None, [{"role": "user", "content": "hello"}])
    await chats.delete("u-1", "chat-0001")
    await chats.purge_owner("u-1")

    assert await queued(holds) == []


async def test_a_branch_holds_and_every_way_of_removing_chats_releases(db_gateway):
    chats, holds = chat_store(db_gateway)
    await chats.put("u-1", "chat-0001", "T", None, with_file())
    branch = (await chats.branch("u-1", "chat-0001", 1))["chat_id"]
    assert ("hold", branch, [F1]) in await queued(holds)

    folder = await chats.create_folder("u-1", "Work")
    await chats.update("u-1", branch, {"folder_id": folder["id"]})
    await chats.delete_folder("u-1", folder["id"], set())
    assert ("release", branch, []) in await queued(holds)

    await chats.delete_all("u-1")
    assert ("release", "chat-0001", []) in await queued(holds)

    await chats.put("u-1", "chat-0002", "T", None, with_file())
    await chats.purge_owner("u-1")
    assert ("release_all", "", []) in await queued(holds)


async def test_a_queue_that_cannot_be_written_does_not_fail_the_chat(db_gateway):
    from src.document_store import DbGatewayError

    class Broken(ChatFileHolds):
        async def hold(self, owner, chat_id, ids):
            raise DbGatewayError("no storage")

    chats = ChatStore(db_gateway, ShareStore(db_gateway), Broken(db_gateway))

    assert (await chats.put("u-1", "chat-0001", "T", None, with_file()))["message_count"] == 2


class FakeHolds:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.fail: Exception | None = None
        self.during = None

    async def _call(self, call: tuple) -> None:
        if self.during:
            await self.during()
        if self.fail:
            raise self.fail
        self.calls.append(call)

    async def hold(self, uid, chat_id, ids):
        await self._call(("hold", uid, chat_id, len(ids)))

    async def release(self, uid, chat_ids):
        await self._call(("release", uid, chat_ids))

    async def release_all(self, uid):
        await self._call(("release_all", uid))


def sender(db_gateway, *existing: str):
    queue, armory = ChatFileHolds(db_gateway), FakeHolds()

    async def exists(owner, chat_id):
        return chat_id in existing

    return queue, armory, HoldSender(queue, armory, exists, idle=5.0, first_retry=0.01)


async def test_a_hold_is_sent_in_groups_and_leaves_the_queue(db_gateway):
    queue, armory, send = sender(db_gateway, "chat-0001")
    await queue.hold("u-1", "chat-0001", [f"f_{n:032x}" for n in range(501)])
    await queue.release("u-1", "chat-0002")
    await queue.release_account("u-2")

    assert await send.send_pending() is True
    assert sorted(armory.calls) == [("hold", "u-1", "chat-0001", 1), ("hold", "u-1", "chat-0001", 500),
                                    ("release", "u-1", ["chat-0002"]), ("release_all", "u-2")]
    assert await queue.pending() == []


@pytest.mark.parametrize(("error", "complete", "left"), [
    (HoldsUnreachable(), False, 1), (HoldNotAccepted(), False, 1), (HoldRefused(), True, 0)])
async def test_a_failed_call_stays_and_a_refused_one_is_dropped(db_gateway, error, complete, left):
    queue, armory, send = sender(db_gateway, "chat-0001")
    await queue.hold("u-1", "chat-0001", [F1])
    armory.fail = error

    assert await send.send_pending() is complete
    assert len(await queue.pending()) == left


async def test_calls_that_no_longer_apply_are_dropped(db_gateway):
    queue, armory, send = sender(db_gateway, "chat-back")
    await queue.hold("u-1", "chat-gone", [F1])
    await queue.release("u-1", "chat-back")

    assert await send.send_pending() is True
    assert armory.calls == [] and await queue.pending() == []


async def test_a_call_replaced_while_being_sent_stays_queued(db_gateway):
    queue, armory, send = sender(db_gateway, "chat-0001")
    await queue.hold("u-1", "chat-0001", [F1])
    armory.during = lambda: queue.release("u-1", "chat-0001")

    await send.send_pending()

    assert [doc["op"] for doc in await queue.pending()] == ["release"]


async def test_the_running_sender_wakes_for_a_new_call_and_retries(db_gateway):
    queue, armory, send = sender(db_gateway, "chat-0001")
    armory.fail = HoldsUnreachable()
    task = asyncio.create_task(send.run())
    try:
        await queue.hold("u-1", "chat-0001", [F1])
        await asyncio.sleep(0.05)
        armory.fail = None
        async with asyncio.timeout(2):
            while await queue.pending():
                await asyncio.sleep(0.01)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert armory.calls == [("hold", "u-1", "chat-0001", 1)]


@pytest.mark.parametrize(("status", "error"), [(200, None), (400, HoldRefused), (422, HoldRefused),
                                               (401, HoldNotAccepted), (404, HoldNotAccepted),
                                               (503, HoldNotAccepted), (None, HoldsUnreachable)])
async def test_the_armory_client_sorts_the_answers(auth_stack, status, error):
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status is None:
            raise httpx.ConnectError("down")
        return httpx.Response(status, json={})

    async with httpx.AsyncClient(base_url="http://armory", transport=httpx.MockTransport(answer)) as http:
        client = ArmoryHolds(http, auth_stack["stronghold"])
        if error:
            with pytest.raises(error):
                await client.release("u-1", ["chat-0001"])
        else:
            await client.release("u-1", ["chat-0001"])

    assert seen[0].url.path == "/holds/release" and "x-citadel-requester" not in seen[0].headers
    assert json.loads(seen[0].content) == {"uid": "u-1", "chat_ids": ["chat-0001"]}


def test_the_app_sends_a_hold_after_a_chat_is_saved(client, armory):
    armory.handler = lambda request: httpx.Response(200, json={"held": []})

    assert client.put("/chats/chat-0001-aaaa", json={"title": "T", "messages": with_file()}).status_code == 200

    deadline = time.monotonic() + 3
    while not (sent := [r for r in armory.requests if r.url.path == "/holds"]) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert sent and json.loads(sent[0].content)["file_ids"] == [F1]
