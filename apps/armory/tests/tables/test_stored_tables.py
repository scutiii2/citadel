"""A table that is gone from memory is read again from the account's stored file."""

from __future__ import annotations

import pytest

from src.capabilities.tables.utils import stored, tables
from src.services import identity_context
from src.services.user_files.runtime import FilesRuntime
from src.services.user_files.service import Settings, chunks_of


@pytest.fixture
def files(monkeypatch, tmp_path):
    runtime = FilesRuntime(Settings(store_dir=tmp_path / "store", signing_key=b"x" * 32))
    monkeypatch.setattr(stored.files_runtime, "get_runtime", lambda _: runtime)
    monkeypatch.setattr(identity_context, "current_uid", lambda: "account-a")
    try:
        yield {name: runtime.call(runtime.files.upload("account-a", name, chunks_of(content))).file_id
               for name, content in (("sales.csv", b"region,units\nNorth,12\nSouth,7\n"),
                                     ("empty.csv", b"region,units\n"), ("notes.md", b"a,b\n1,2\n"))}
    finally:
        runtime.close()


def registry() -> tables.TableRegistry:
    """A new store, as after a restart."""
    return tables.TableRegistry(source=tables.registry._source)


def test_a_file_id_gives_the_table_again_after_expiry_and_restart(files):
    now = [0.0]
    store = tables.TableRegistry(source=tables.registry._source, clock=lambda: now[0])
    table = store.get(files["sales.csv"], "alice")
    assert (table.id, table.filename, table.row_count) == (files["sales.csv"], "sales.csv", 2)
    assert store.get(files["sales.csv"], "alice") is table and len(store) == 1
    now[0] = tables.TTL_SECONDS + 1
    assert store.get(files["sales.csv"], "alice").row_count == 2
    assert registry().get(files["sales.csv"], "alice").row_count == 2


def test_another_account_gets_nothing_from_the_file_or_from_the_cache(files, monkeypatch):
    store = registry()
    assert store.get(files["sales.csv"], "alice") is not None
    monkeypatch.setattr(identity_context, "current_uid", lambda: "account-b")
    assert store.get(files["sales.csv"], "bob") is None
    assert registry().get(files["sales.csv"], "bob") is None
    monkeypatch.setattr(identity_context, "current_uid", lambda: "")
    assert registry().get(files["sales.csv"], "alice") is None


def test_what_is_no_table_stays_not_found(files):
    for table_id in (files["empty.csv"], files["notes.md"], "f_" + "0" * 32, "uXgEaXkvfz9YmjtXh6wunA"):
        assert registry().get(table_id, "alice") is None
    assert registry().get(files["sales.csv"], "") is None
