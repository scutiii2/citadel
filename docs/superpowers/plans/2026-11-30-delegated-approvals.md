# Delegated Approvals Implementation Plan

**Goal:** A delegated agent asks the user before a tool runs, through the chat of the turn that delegated to it.

**Problem:** `delegation.call` sends every delegate `approval_mode="deny"` when the turn asks. In Auto or "Ask every time" a specialist therefore cannot run any tool, reads included, and the user is never asked.

**Architecture:** The delegate runs in `ask` mode with the turn's allowed tools and read-only allowance. Its `approval_request` travels up the same MCP progress stream as elicitations do. Each hop gives it a fresh id and records a relay; `decide` follows the relay back down. Time limits pause while an approval is open. Only `apps/legion` changes: Stronghold, Portcullis and Ember already handle these events and show the event's `label`.

**Tech Stack:** Python 3, asyncio, MCP, pytest (`uv run pytest`).

## Global Constraints

- Work in the current checkout and branch. No worktree, no new branch, no push.
- One commit at the end, ending with the repository's usual `Co-Authored-By` line.
- Run only the tests named below, once. No full suite, no Docker.
- Fail closed: a delegate whose question cannot reach the user stays in `deny`.
- Chat setting "Allow all" keeps today's behaviour, except in a tainted turn (Task 2).
- The "Asking <agent>" approval for `delegate_to_agent` itself stays as it is.
- Paths below are relative to `apps/legion`.

---

### Task 1: Time limits pause while an approval is open

Today only elicitations pause the turn, plan step and architect unit limits. A delegate waiting up to 240 s for a click would otherwise hit the 270 s step limit or the 180 s unit limit.

**Files:**
- Modify: `src/providers/deadlines.py`
- Modify: `src/runtime/approvals.py` (`review`)
- Test: `tests/test_approvals.py`

- [ ] **Step 1: Add the failing test** (below the other `review` tests; add `from src.providers import deadlines` to the imports)

```python
def test_waiting_for_approval_does_not_count_against_a_time_limit() -> None:
    async def on_event(event):
        if event["type"] == "approval_request":
            asyncio.get_running_loop().call_later(0.3, approvals.BROKER.decide, REQUEST, "s1", "allow")

    async def scenario():
        async with deadlines.deadline(0.1):
            return await approvals.review(REQUEST, "s1", "tool_x", "Tool X", {}, on_event)

    assert under(approvals.ApprovalPolicy("ask"), scenario) is None
```

- [ ] **Step 2: Pause on approval events.** In `src/providers/deadlines.py` change the module docstring to `"""Turn and unit time limits that stop counting while the user answers a question or an approval."""`, then replace `UserWaits.__doc__` and `note`, and add the two sets above the class:

```python
_OPENS = frozenset({"elicitation_request", "approval_request"})
_CLOSES = frozenset({"elicitation_resolved", "approval_resolved"})


class UserWaits:
    """Pauses the limits active now while any question or approval seen by one tool step is open."""

    def __init__(self) -> None:
        self._deadlines = _active.get()
        self._open: set[str] = set()

    def note(self, event: dict[str, Any]) -> None:
        kind, key = event.get("type"), str(event.get("id") or "")
        if kind in _OPENS and key not in self._open:
            self._open.add(key)
            for entry in self._deadlines:
                entry.hold()
        elif kind in _CLOSES and key in self._open:
            self._open.remove(key)
            for entry in self._deadlines:
                entry.release()
```

`close()` stays as it is.

- [ ] **Step 3: Pause the asking agent's own limits.** `review` waits outside `dispatch_with_progress`, so it must note its own events. In `src/runtime/approvals.py` add `from src.providers import deadlines` and replace the three lines from `await on_event(step_event("approval_request", ...))` to `await on_event(step_event("approval_resolved", ...))` with:

```python
    request = step_event("approval_request", id=step_id, tool=tool, label=label, arguments=arguments)
    waits = deadlines.UserWaits()
    waits.note(request)
    try:
        await on_event(request)
        outcome = await BROKER.wait(request_id, step_id)
    finally:
        waits.close()
    await on_event(step_event("approval_resolved", id=step_id, outcome=outcome))
```

- [ ] **Step 4: Run**

`uv run pytest -q tests/test_approvals.py tests/test_elicitation.py`
Expected: PASS

---

### Task 2: Relay a delegate's approval to the user and the answer back

**Files:**
- Modify: `src/runtime/approvals.py`
- Modify: `src/agents/agent_events.py` (`_PASS_THROUGH`)
- Modify: `src/agents/agent_config.py` (policy construction)
- Modify: `src/agents/roles/orchestrator/delegation.py`
- Modify: `src/server.py` (`decide`)
- Modify: `README.md` ("Asking before tools run")
- Test: `tests/test_approvals.py`, `tests/test_agent_events.py`

**Interfaces produced:**
- `ApprovalPolicy.request_id: str = ""`
- `approvals.REQUEST_EVENTS`, `approvals.relayed(policy, event, url, child_request_id, uid) -> dict | None`
- `approvals.relay_for(request_id, step_id, uid) -> Relay | None`
- `approvals.drop_relays(request_id, child_request_id) -> list[str]`
- `delegation._child_approval(parent, relayable) -> dict`
- `delegation.answer_approval(url, request_id, step_id, decision) -> dict`

- [ ] **Step 1: Add the failing tests** to `tests/test_approvals.py` (add `from src.runtime import internal_auth` to the imports)

```python
def test_delegate_approval_follows_the_turn() -> None:
    asking = approvals.ApprovalPolicy("ask", {"tool_x"}, read_only_check=lambda name: True)
    assert delegation._child_approval(asking, relayable=True) == {
        "approval_mode": "ask", "allowed_tools": ["tool_x"], "allow_read_only": True}
    assert delegation._child_approval(asking, relayable=False) == {"approval_mode": "deny"}
    tainted = approvals.ApprovalPolicy("off", tainted=True, read_only_check=lambda name: True)
    assert delegation._child_approval(tainted, relayable=True) == {"approval_mode": "ask", "allowed_tools": []}
    assert delegation._child_approval(approvals.ApprovalPolicy("off"), relayable=True) == {"approval_mode": "off"}


def test_an_answer_reaches_the_delegate_and_always_holds_for_the_turn() -> None:
    policy = approvals.ApprovalPolicy("ask", request_id=REQUEST)
    uid = internal_auth.current_requester().uid
    event = {"type": "approval_request", "id": "s1", "tool": "tool_x", "label": "Tool X", "agent_label": "Server Ops"}
    shown = approvals.relayed(policy, event, "http://x/mcp", "child-1", uid)
    assert shown["id"] != "s1" and shown["label"] == "Server Ops: Tool X"
    # A second hop gives a new id and does not name the agent twice.
    outer = approvals.ApprovalPolicy("ask", request_id="req-0")
    assert approvals.relayed(outer, shown, "http://y/mcp", REQUEST, uid)["label"] == "Server Ops: Tool X"
    approvals.drop_relays("req-0", REQUEST)

    answer = AsyncMock(return_value={"decided": True})
    with patch.object(delegation, "answer_approval", answer):
        assert run(server.decide(REQUEST, shown["id"], "always")) == {"decided": True}
    answer.assert_awaited_once_with("http://x/mcp", "child-1", "s1", "always")
    assert policy.allowed_tools == {"tool_x"}

    resolved = approvals.relayed(
        policy, {"type": "approval_resolved", "id": "s1", "outcome": "always"}, "http://x/mcp", "child-1", uid)
    assert resolved["id"] == shown["id"]
    assert run(server.decide(REQUEST, shown["id"], "allow")) == {"decided": False}


def test_only_the_asking_account_may_answer_a_relayed_approval() -> None:
    policy = approvals.ApprovalPolicy("ask", request_id=REQUEST)
    event = {"type": "approval_request", "id": "s1", "tool": "tool_x"}
    shown = approvals.relayed(policy, event, "http://x/mcp", "child-1", "someone-else")
    assert run(server.decide(REQUEST, shown["id"], "allow")) == {"decided": False}
    assert approvals.drop_relays(REQUEST, "child-1") == [shown["id"]]
```

In `tests/test_agent_events.py` replace the last assertion of `test_forwarded_translates_tokens_and_drops_usage`:

```python
    approval = {"type": "approval_request", "id": "s1", "agent_id": "calc"}
    assert agent_events.forwarded(approval, "step-9") == approval
```

- [ ] **Step 2: Add the relay to `src/runtime/approvals.py`.** Add `import threading` and `from uuid import uuid4`. Add this field at the end of `ApprovalPolicy`:

```python
    # The ask() this policy belongs to: a delegate's relayed question is answered under it. "" cannot relay.
    request_id: str = ""
```

Add at the end of the file:

```python
# --- relay through delegation -------------------------------------------------------------------

REQUEST_EVENTS = ("approval_request", "approval_resolved")


@dataclass(frozen=True)
class Relay:
    """Where the answer to a delegate's approval goes."""

    url: str
    request_id: str  # the delegate's
    step_id: str  # the delegate's
    tool: str
    uid: str
    policy: ApprovalPolicy  # the relaying turn's, so "always" also holds for its later delegates


_relays: dict[tuple[str, str], Relay] = {}
_relays_lock = threading.Lock()


def _named(event: dict[str, Any]) -> str:
    """The card's title with the asking agent in front, once however many hops relay it."""
    label = str(event.get("label") or event.get("tool") or "")
    agent = str(event.get("agent_label") or "")
    return label if not agent or label.startswith(f"{agent}: ") else f"{agent}: {label}"


def relayed(
    policy: ApprovalPolicy, event: dict[str, Any], url: str, child_request_id: str, uid: str,
) -> dict[str, Any] | None:
    """A delegate's approval event as this turn's stream carries it, or None to drop it. Step ids can
    repeat between agents, so each question gets a fresh one. Called before the event is shown."""
    step_id = str(event.get("id") or "")
    if not step_id:
        return None
    if event.get("type") == "approval_request":
        shown_id = uuid4().hex
        with _relays_lock:
            _relays[(policy.request_id, shown_id)] = Relay(
                url, child_request_id, step_id, str(event.get("tool") or ""), uid, policy)
        return {**event, "id": shown_id, "label": _named(event)}
    with _relays_lock:
        for key, relay in _relays.items():
            if (key[0], relay.request_id, relay.step_id) == (policy.request_id, child_request_id, step_id):
                del _relays[key]
                return {**event, "id": key[1]}
    return None


def drop_relays(request_id: str, child_request_id: str) -> list[str]:
    """Forget one finished delegate's open approvals and return the ids the user saw."""
    with _relays_lock:
        keys = [key for key, relay in _relays.items()
                if key[0] == request_id and relay.request_id == child_request_id]
        for key in keys:
            del _relays[key]
    return [shown_id for _, shown_id in keys]


def relay_for(request_id: str, step_id: str, uid: str) -> Relay | None:
    with _relays_lock:
        relay = _relays.get((request_id, step_id))
    return relay if relay is not None and relay.uid == uid else None
```

Update the module docstring: replace the `deny` bullet with

```text
* ``deny``  - a tool needing approval is refused outright. A delegated agent
  gets this only when its question has no way back to the user; otherwise it
  asks (``ask``) and the delegating turn relays the question and the answer.
```

and change the `DELEGATED` text to:

```python
DELEGATED = "This tool needs the user's approval, which cannot be asked for from this delegated step, so it was not run."
```

- [ ] **Step 3: Let the events through.** In `src/agents/agent_events.py` add `"approval_request", "approval_resolved",` to `_PASS_THROUGH`.

- [ ] **Step 4: Give the policy its request id.** In `src/agents/agent_config.py` add `request_id=request_id or "",` to the `approvals.ApprovalPolicy(...)` call.

- [ ] **Step 5: Change `delegation.py`.**

Add above `answer_elicitation`:

```python
def _child_approval(parent: approvals.ApprovalPolicy, relayable: bool) -> dict[str, Any]:
    """The delegate's approval arguments. It asks only when its question can reach the user."""
    if parent.mode == "off" and not parent.tainted:
        return {"approval_mode": "off"}
    if parent.mode == "deny" or not relayable:
        return {"approval_mode": "deny"}
    arguments: dict[str, Any] = {"approval_mode": "ask", "allowed_tools": sorted(parent.allowed_tools)}
    if parent.read_only_check is not None and not parent.tainted:
        arguments["allow_read_only"] = True
    return arguments


async def answer_approval(url: str, request_id: str, step_id: str, decision: str) -> dict[str, Any]:
    """Carry the user's decision one hop down, to the delegate that is waiting."""
    return await _call_tool(url, "decide", {"request_id": request_id, "step_id": step_id, "decision": decision})
```

In `_progress_forwarder`, next to `policy = elicitations.current()`:

```python
    approval = approvals.current()
    uid = internal_auth.current_requester().uid
```

and replace the body of `if out is not None:` with:

```python
                if child_id and out.get("type") in approvals.REQUEST_EVENTS:
                    # Recorded under a fresh id before it is shown, so an answer always finds its way back.
                    out = approvals.relayed(approval, out, url, child_id, uid)
                    if out is None:
                        return
                if policy.enabled and child_id:
                    # Recorded before it is shown, so an answer always finds its way back.
                    elicitations.note_relayed(policy, out, url, child_id)
                sink(out)
```

In `call`, delete the comment and the `approval_mode = ...` line. After `child_id = ...` add:

```python
    parent = approvals.current()
    relayable = bool(sink and child_id and parent.request_id)
```

In the `arguments` dict replace `"approval_mode": approval_mode,` with `**_child_approval(parent, relayable),`.

In the `finally` block, inside `if child_id:`, add after the elicitation loop:

```python
            for approval_id in approvals.drop_relays(parent.request_id, child_id):
                agent_events.emit({"type": "approval_resolved", "id": approval_id, "outcome": "cancelled"})
```

- [ ] **Step 6: Follow the relay in `server.decide`.** Replace its body (keep the docstring and add the sentence "A delegate's question is answered through the turn that relayed it, by the same account only."):

```python
    if approvals.BROKER.decide(request_id, step_id, decision):
        return {"decided": True}
    relay = approvals.relay_for(request_id, step_id, internal_auth.current_requester().uid)
    if relay is None:
        return {"decided": False}
    result = await delegation.answer_approval(relay.url, relay.request_id, relay.step_id, decision)
    if decision == "always" and result.get("decided"):
        relay.policy.allowed_tools.add(relay.tool)
    return result
```

- [ ] **Step 7: Update `README.md`, section "Asking before tools run".** Replace the `deny` bullet with:

```markdown
- `deny`: a tool that would need asking is refused at once.

A delegated agent of a turn that asks runs in `ask` mode with the turn's `allowed_tools` and
read-only allowance. Its `approval_request` is relayed up the delegating turn's stream under a new
id, with the agent's name in the label, and `decide` carries the answer back down, from the same
account only. `always` also holds for the delegating turn's later delegates. Where there is no way
back (no event stream or no request id) the delegate gets `deny`. A tainted turn makes its
delegates ask even when approvals are off. Turn, plan step and architect unit time limits do not
count the wait.
```

In the next paragraph replace "A delegated agent (`deny`) still cannot run a tool that would need asking." with "A delegated agent follows the same rules."

- [ ] **Step 8: Run**

`uv run pytest -q tests/test_approvals.py tests/test_agent_events.py tests/test_delegation.py tests/test_read_only_approvals.py tests/test_private_approvals.py tests/test_plan_mode.py tests/test_elicitation.py`
Expected: PASS

- [ ] **Step 9: Commit** `fix(legion): let delegated agents ask the user before a tool runs`

---

## Live check after publishing (user)

Rebuild `legion`, open a new chat on **Auto**, send test prompt 7.

1. Card "Asking Server Ops": Allow once. App list and log read run without a card.
2. Card "Server Ops: Restart App": Deny. The app is not restarted and the answer says so.
3. Send again, Allow once on both. The app is running and watched.
4. Leave one card open for 6 minutes: it counts as no after 4 minutes and the turn still answers.
