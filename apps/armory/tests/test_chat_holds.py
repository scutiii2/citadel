"""Chat holds: a held file lives until the last chat holding it is removed."""
import json

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from src import holds_routes
from src.capabilities.media_downloader.utils.store.file_store import FileStore as MediaStore
from src.capabilities.pdf_merger.utils.models import FileInfo
from src.services.chat_holds import ChatHolds, HoldTarget
from src.services.file_errors import FileError
from src.services.user_files.runtime import FilesRuntime
from src.services.user_files.service import Settings, chunks_of
from src.services.user_files.store import FileStore
from tests.auth_helpers import FreshHeaders

UNKNOWN = "f_" + "0" * 32


def user_store(root, now, max_session=2000):
    return FileStore(root, ttl_seconds=100, max_file_bytes=1000, max_session_bytes=max_session, clock=lambda: now[0])


async def add(store, session="u1", data=b"hello"):
    async def chunks():
        yield data

    pending = await store.write_stream(session, chunks())
    return await store.commit(pending, name="a.txt", mime="text/plain", kind="text", pages=0)


async def test_a_held_file_outlives_its_lifetime_until_the_last_chat_lets_go(tmp_path):
    now = [1000.0]
    store = user_store(tmp_path, now)
    stored = await add(store)
    assert await store.hold("u1", "chat-a", [stored.file_id, UNKNOWN]) == [stored.file_id]
    await store.hold("u1", "chat-b", [stored.file_id])
    now[0] = 10_000.0

    assert await store.sweep() == 0
    seen = store.get(stored.file_id, "u1")
    assert seen.expires_at == 10_100.0 and FileInfo.of(seen).kept
    assert [f.file_id for f in store.list("u1")] == [stored.file_id] and store.session_usage("u1") == 5

    assert await store.release("u1", ["chat-a"]) == 0
    assert await store.release("u1", ["chat-b"]) == 1
    assert store.list("u1") == [] and not store.path(stored).exists()
    assert await store.release("u1", ["chat-b"]) == 0


async def test_only_the_owner_holds_or_releases_and_only_a_live_file(tmp_path):
    now = [1000.0]
    store = user_store(tmp_path, now)
    mine, free = await add(store), await add(store)

    assert await store.hold("u2", "chat-a", [mine.file_id]) == []
    await store.hold("u1", "chat-a", [mine.file_id])
    assert await store.release("u2", None) == 0
    now[0] = 10_000.0
    assert await store.hold("u1", "chat-a", [free.file_id]) == []  # already expired
    assert await store.sweep() == 1
    assert await store.release("u1", None) == 1


async def test_holds_survive_a_restart_and_old_sidecars_still_load(tmp_path):
    now = [1000.0]
    store = user_store(tmp_path, now)
    held, old = await add(store), await add(store)
    await store.hold("u1", "chat-a", [held.file_id])
    meta = store._meta_path(old)
    before_holds = json.loads(meta.read_text("utf-8"))
    del before_holds["holders"]
    meta.write_text(json.dumps(before_holds), "utf-8")

    fresh = user_store(tmp_path, now)
    assert await fresh.load_index() == 2
    now[0] = 10_000.0
    assert [f.file_id for f in fresh.list("u1")] == [held.file_id]


async def test_a_held_file_still_counts_toward_the_cap(tmp_path):
    now = [1000.0]
    store = user_store(tmp_path, now, max_session=8)
    stored = await add(store)
    await store.hold("u1", "chat-a", [stored.file_id])
    now[0] = 10_000.0

    with pytest.raises(FileError) as error:
        await add(store)

    assert "Delete old chats or files" in error.value.message


async def test_media_downloads_are_held_the_same_way(tmp_path):
    now = [1000.0]
    store = MediaStore(tmp_path, ttl_seconds=100, max_file_bytes=1000, max_session_bytes=2000, clock=lambda: now[0])
    source = await store.make_work_dir() / "v.mp4"
    source.write_bytes(b"x" * 10)
    stored = await store.commit_file("uid:u1", source, name="v.mp4", mime="video/mp4", kind="video", duration=None)
    await store.hold("uid:u1", "chat-a", [stored.file_id])
    now[0] = 10_000.0

    assert await store.sweep() == 0 and store.get(stored.file_id, "uid:u1").holders == ("chat-a",)
    assert await store.release("uid:u1", ["chat-a"]) == 1


STRONGHOLD = FreshHeaders(caller="stronghold")


@pytest.fixture
def runtime(tmp_path):
    runtime = FilesRuntime(Settings(store_dir=tmp_path / "routes", signing_key=b"x" * 32,
                                    public_base_url="http://testserver"))
    try:
        yield runtime
    finally:
        runtime.close()


def client_for(runtime, *extra):
    shared = HoldTarget("files", lambda action: runtime.call(action(runtime.files.store)), lambda uid: uid)
    app = Starlette()
    holds_routes.install_holds_routes(app, ChatHolds([shared, *extra]))
    return TestClient(app)


def test_stronghold_holds_and_releases_an_accounts_files(runtime):
    stored = runtime.call(runtime.files.upload("account-alice", "n.txt", chunks_of(b"hello")))
    body = {"uid": "account-alice", "chat_id": "chat-0001", "file_ids": [stored.file_id]}
    with client_for(runtime) as client:
        assert client.post("/holds", json=body, headers=STRONGHOLD).json() == {"held": [stored.file_id]}
        other = {"uid": "account-bob", "all": True}
        assert client.post("/holds/release", json=other, headers=STRONGHOLD).json() == {"released": 0}
        mine = {"uid": "account-alice", "chat_ids": ["chat-0001"]}
        assert client.post("/holds/release", json=mine, headers=STRONGHOLD).json() == {"released": 1}


def test_no_other_caller_and_no_bad_body_is_accepted(runtime):
    body = {"uid": "account-alice", "chat_id": "chat-0001", "file_ids": []}
    with client_for(runtime) as client:
        assert client.post("/holds", json=body).status_code == 401
        for caller in ("portcullis", "legion"):
            assert client.post("/holds", json=body, headers=FreshHeaders(caller=caller)).status_code == 403
        for path, bad in (("/holds", {"uid": "a"}), ("/holds", {**body, "file_ids": ["f_1"] * 501}),
                          ("/holds/release", {"uid": "a"}),
                          ("/holds/release", {"uid": "a", "all": True, "chat_ids": ["c"]})):
            assert client.post(path, json=bad, headers=STRONGHOLD).status_code == 422, bad


def test_a_store_that_fails_answers_503_after_the_others_are_done(runtime):
    def down(action):
        raise RuntimeError("media downloader is not available")

    stored = runtime.call(runtime.files.upload("account-alice", "n.txt", chunks_of(b"hello")))
    body = {"uid": "account-alice", "chat_id": "chat-0001", "file_ids": [stored.file_id]}
    with client_for(runtime, HoldTarget("media", down, lambda uid: "uid:" + uid)) as client:
        assert client.post("/holds", json=body, headers=STRONGHOLD).status_code == 503
    assert runtime.files.store.get(stored.file_id, "account-alice").holders == ("chat-0001",)
