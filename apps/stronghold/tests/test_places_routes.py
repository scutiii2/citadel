"""Places routes: privacy, comments with photos and the purge."""

import base64

from tests.helpers import login

PLACE = {"name": "Ramen Ya", "lat": 14.5, "lon": 121.0}
JPEG = base64.b64encode(b"\xff\xd8\xff" + b"0" * 20).decode()


def test_places_are_private_and_photos_are_served_safely(client):
    login(client, "alice")
    made = client.post("/places", json=PLACE)
    assert made.status_code == 201
    place = made.json()
    assert "owner" not in place and "key" not in place
    url = f"/places/{place['id']}"
    comment = client.post(f"{url}/comments", json={"text": "good"}).json()
    base = f"{url}/comments/{comment['id']}/photos"
    assert client.post(base, json={"data": "not base64!"}).status_code == 422
    photo = client.post(base, json={"data": JPEG}).json()["photos"][0]["id"]
    served = client.get(f"{base}/{photo}")
    assert served.headers["content-type"] == "image/jpeg" and served.headers["x-content-type-options"] == "nosniff"
    login(client, "bob")
    assert client.get(url).status_code == 404 and client.get(f"{base}/{photo}").status_code == 404
    assert client.get("/places").json() == []
    assert client.delete("/places/accounts/not%20a%20uid").status_code == 422