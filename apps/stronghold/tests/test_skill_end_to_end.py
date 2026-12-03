"""An agent proposes, the user approves through the routes, the agent finds and marks it: one store, two doors."""

from src.mcp_tools.scope import Account
from src.mcp_tools.skill_tools import SkillTools
from tests.auth_helpers import identity


def test_propose_approve_search_mark(client):
    tools = SkillTools(client.app.state.skill_files)
    me = Account("u-1")
    other = identity(uid="u-2", username="bo", email="bo@example.com")

    proposed = client.portal.call(tools.propose, me, "Restart an app", "an app is hung", "stop it, then start it", "tool_srv_stopApp")
    skill_id = proposed["id"]
    assert client.portal.call(tools.search, me, "app hung")["count"] == 0  # not usable before approval
    assert [(s["id"], s["status"]) for s in client.get("/skills").json()] == [(skill_id, "proposed")]

    assert client.put(f"/skills/{skill_id}/status", json={"status": "active"}).status_code == 200
    found = client.portal.call(tools.search, me, "app hung")
    assert found["count"] == 1 and found["message"].startswith("1 approved skill(s):\n") and "stop it, then start it" in found["message"]
    assert client.portal.call(tools.mark, me, skill_id, "success")["recorded"] is True
    assert client.get("/skills").json()[0]["successes"] == 1

    assert client.portal.call(tools.search, Account("u-2"), "app hung")["count"] == 0
    assert client.get("/skills", headers=other).json() == []

    for _ in range(3):
        client.portal.call(tools.mark, me, skill_id, "failure")
    assert client.get("/skills").json()[0]["failing"] is True
    assert client.portal.call(tools.search, me, "app hung")["count"] == 0

    assert client.delete("/skills/accounts/u-1").status_code == 204
    assert client.get("/skills").json() == []


def test_update_proposal_reviews_the_same_skill_and_protects_newer_edits(client):
    tools = SkillTools(client.app.state.skill_files)
    me = Account("u-1")
    skill_id = client.portal.call(tools.propose, me, "Review layout", "layout changes", "check spacing", "")["id"]
    path = f"/skills/{skill_id}"
    client.put(f"{path}/status", json={"status": "active"})
    for _ in range(3):
        client.portal.call(tools.mark, me, skill_id, "failure")
    assert client.portal.call(tools.search, me, "layout")["count"] == 0
    candidate, = client.portal.call(tools.search, me, "layout", True)["candidates"]
    assert candidate["id"] == skill_id and candidate["steps"] == "check spacing"
    assert client.portal.call(tools.search, Account("u-2"), "layout", True)["candidates"] == []

    def suggest(revision, steps):
        return client.portal.call(tools.propose, me, "Review layout", "layout changes", steps, "",
                                  skill_id, revision, "Add a missing check.")

    assert suggest(candidate["base_revision"], "check spacing and focus")["ok"]
    assert not suggest(candidate["base_revision"], "replace the pending proposal")["ok"]
    old, = client.get("/skills").json()
    proposal = old["pending_update"]
    assert old["steps"] == "check spacing" and old["status"] == "active" and not proposal["stale"]
    assert not client.portal.call(tools.search, me, "layout")["count"]
    review = {"update_id": proposal["id"], "decision": "apply"}
    other = identity(uid="u-2", username="bo", email="bo@example.com")
    assert client.put(f"{path}/pending-update", json=review, headers=other).status_code == 404
    applied = client.put(f"{path}/pending-update", json=review).json()
    assert (applied["id"], applied["status"], applied["steps"], applied["failures"], applied["pending_update"]) == (
        skill_id, "active", "check spacing and focus", 0, None)
    assert "check spacing and focus" in client.portal.call(tools.search, me, "layout")["message"]

    current, = client.portal.call(tools.search, me, "layout", True)["candidates"]
    assert suggest(current["base_revision"], "check spacing, focus and zoom")["ok"]
    update_id = client.get("/skills").json()[0]["pending_update"]["id"]
    assert client.put(f"{path}/pending-update", json=review).status_code == 404
    assert client.put(path, json={"title": "Review layout", "when_to_use": "layout changes", "steps": "keep my edit"}).status_code == 200
    assert client.get("/skills").json()[0]["pending_update"]["stale"]
    assert client.put(f"{path}/pending-update", json={"update_id": update_id, "decision": "apply"}).status_code == 409
    dismissed = client.put(f"{path}/pending-update", json={"update_id": update_id, "decision": "dismiss"}).json()
    assert dismissed["steps"] == "keep my edit" and dismissed["pending_update"] is None
