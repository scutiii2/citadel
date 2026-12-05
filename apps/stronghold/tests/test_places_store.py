"""Places record: rules, cascade delete and photo files."""

from datetime import date, timedelta

import pytest

from src.places.photos import PhotoFiles
from src.places.rules import PlaceError
from src.places.store import PlaceStore

JPEG = b"\xff\xd8\xff" + b"0" * 20
RAMEN = {"name": "Ramen Ya", "category": "restaurant", "lat": 14.5, "lon": 121.0, "osm_ref": "node/1"}


def run(coro):
    import asyncio

    return asyncio.run(coro)


@pytest.fixture
def store(db_gateway, tmp_path):
    return PlaceStore(db_gateway, PhotoFiles(tmp_path))


def test_same_osm_place_once_and_status_follows_rating(store):
    place, created = run(store.add("u1", RAMEN))
    assert created and place["status"] == "want"
    again, created = run(store.add("u1", RAMEN))
    assert not created and again["id"] == place["id"]
    rated = run(store.patch("u1", place["id"], {"rating": 9}, place["updated_at"]))
    assert rated["status"] == "visited"
    with pytest.raises(PlaceError) as stale:
        run(store.patch("u1", place["id"], {"rating": 8}, place["updated_at"]))
    assert stale.value.status == 409
    with pytest.raises(PlaceError):
        run(store.add_visit("u1", place["id"], date.today() + timedelta(days=3)))
    with pytest.raises(PlaceError):
        run(store.add("u1", {**RAMEN, "osm_ref": "", "lat": 91}))
    with pytest.raises(PlaceError) as other:
        run(store.get("u2", place["id"]))
    assert other.value.status == 404


def test_photos_are_checked_private_and_removed_with_the_place(store, tmp_path):
    place, _ = run(store.add("u1", RAMEN))
    comment = run(store.add_comment("u1", place["id"], "menu https://example.com a@b.co"))
    with pytest.raises(PlaceError):
        run(store.add_photo("u1", place["id"], comment["id"], b"<svg/>"))
    with pytest.raises(PlaceError):
        run(store.add_photo("u1", place["id"], comment["id"], JPEG + b"0" * 5_300_000))
    comment = run(store.add_photo("u1", place["id"], comment["id"], JPEG))
    photo = comment["photos"][0]["id"]
    assert run(store.read_photo("u1", place["id"], comment["id"], photo)) == (JPEG, "image/jpeg")
    with pytest.raises(PlaceError):
        run(store.read_photo("u2", place["id"], comment["id"], photo))
    run(store.delete("u1", place["id"]))
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
    assert run(store.list("u1")) == []


def test_quota_and_purge(store, tmp_path, monkeypatch):
    place, _ = run(store.add("u1", RAMEN))
    comment = run(store.add_comment("u1", place["id"], ""))
    monkeypatch.setattr("src.places.rules.QUOTA_BYTES", len(JPEG))
    run(store.add_photo("u1", place["id"], comment["id"], JPEG))
    with pytest.raises(PlaceError):
        run(store.add_photo("u1", place["id"], comment["id"], JPEG))
    run(store.purge("u1"))
    assert run(store.list("u1")) == [] and not (tmp_path / "u1").exists()
