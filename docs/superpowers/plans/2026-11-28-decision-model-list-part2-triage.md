# Decision model list, Part 2 (triage follows the list) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Triage and ticket questions follow the Triage Assistant's model list, so a down Laya passes them to the next model.

**Architecture:** Stronghold asks the agent `triage-assistant` by name and stops sending `local_only`; Legion drops that request field. Ember stops calling the answer local.

**Tech Stack:** Python 3 (Stronghold, Legion), Vue 3 and TypeScript (Ember), pytest, Vitest.

**Spec:** `docs/superpowers/specs/2026-11-28-decision-model-list-design.md`

## Global Constraints

- All paths are relative to `D:\User\Documents\Programming\Applications\Citadel`.
- The Triage form's 4,000-character limit stays.
- The agent is asked by the id `triage-assistant`, not as the first running decision agent.
- Python tests run from the service folder with `UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q -p no:warnings <files>`.
- Keep each file's existing line endings.
- Stronghold and Legion are deployed together: a new Legion refuses an old Stronghold's `local_only`.

---

### Task 1: Stronghold asks the Triage Assistant by name

**Files:**
- Modify: `apps/stronghold/src/triage/questions.py`, `src/agents/directory.py`, `README.md`
- Test: `apps/stronghold/tests/test_triage.py`, `tests/test_agent_directory.py`

**Interfaces:**
- Consumes: `AgentDirectory.get(agent_id) -> AgentEntry | None` (running agents only).
- Produces: `questions.TRIAGE_AGENT_ID = "triage-assistant"`; `build_request` returns `{"text", "questions"}` and `"trace"` when asked. `AgentDirectory.find_by_provider` is removed.

- [ ] **Step 1: Tests.** In `tests/test_triage.py`, delete this line from the expected request of the choice question:

```python
        "local_only": True,  # Laya answers alone: no fallback to Jev
```

and add after `test_ask_is_unavailable_without_laya`:

```python
def test_the_triage_assistant_is_asked_by_name_not_the_first_decision_agent(
    client: TestClient, agent: FakeAgent, tmp_path: Path, monkeypatch
) -> None:
    as_admin(client)
    run_agents(tmp_path)
    for name, key, record in (
        ("config_agents.json", "agents", {"id": "confidentiality-checker", "label": "Checker", "url": "http://checker.internal/mcp"}),
        ("agent_definitions.json", "defined", {"id": "confidentiality-checker", "label": "Checker", "llm": {"provider": "decision"}}),
    ):
        data = json.loads((tmp_path / name).read_text(encoding="utf-8"))
        data[key].insert(0, record)
        (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")
    calls: list = []
    laya_answers(agent, monkeypatch, {"type": "noul", "noul": 0.9, "answer_confidence": 0.9, "uncertain": False}, calls)

    assert client.post(ASK, json=YES_NO).status_code == 200
    assert calls[0]["url"] == LAYA_URL
```

In `tests/test_agent_directory.py` delete the whole test `test_router_is_not_discovered_as_triage_assistant`.

- [ ] **Step 2: `src/triage/questions.py`.**

Replace `DECISION_PROVIDER = "decision"` with `TRIAGE_AGENT_ID = "triage-assistant"`.

Replace `TEXT_MAX = 4000  # Laya's own gateway limit` with `TEXT_MAX = 4000  # the Triage form's limit; Laya reads no more`.

In `build_request`, replace the docstring's first words `ai_agent's Laya question format` with `Legion's decision question format`, delete the `# local_only:` comment line, and build the request as:

```python
    request: dict[str, Any] = {"text": text, "questions": {QID: spec}}
```

In `TriageQuestions.ask`, replace the lookup line with:

```python
        agent = await self._directory.get(TRIAGE_AGENT_ID)
```

In the module docstring replace `the JSON question Laya\nreads` with `the JSON question Legion's decision agents\nread`.

- [ ] **Step 3: `src/agents/directory.py`.** Delete the whole `find_by_provider` method.

- [ ] **Step 4: `README.md`.** In the `/triage/titles`, `/triage/ask` row replace `the Triage Assistant (Laya)` with `the Triage Assistant (agent \`triage-assistant\`, which asks its own model list)`.

- [ ] **Step 5: Run** from `apps/stronghold`: `tests/test_triage.py tests/test_agent_directory.py`. Expected: all pass.

---

### Task 2: Legion drops `local_only`

**Files:**
- Modify: `apps/legion/src/providers/decision/contract.py`, `provider.py`, `strategy.py`, `src/agents/roles/router/router_engine.py`, `README.md`
- Test: `apps/legion/tests/test_decision_contract.py`, `test_decision_provider.py`, `test_decision_strategy.py`

**Interfaces:**
- Produces: `DecisionRequest(text, questions, min_confidence=None)`. A request with `local_only` is refused as an unknown field.

- [ ] **Step 1: Tests.**

`test_decision_contract.py`: the assertion becomes `assert request.min_confidence is None`.

`test_decision_strategy.py`: delete `test_local_only_skips_jev` and `test_local_only_forces_laya_on_jev_only_agent`.

`test_decision_provider.py`: in `test_answer_runs_the_agents_strategy` drop `, local_only=request.local_only` from `seen.update(...)` and `, "local_only": False` from the expected dict. Add:

```python
def test_local_only_is_no_longer_a_request_field():
    question = {"q": {"type": "noul", "instructions": "?"}}
    with pytest.raises(ValueError, match=r"unknown field\(s\): local_only"):
        provider.parse_request(json.dumps({"text": "hi", "questions": question, "local_only": True}))
```

- [ ] **Step 2: `contract.py`.** Delete the comment `# Only gateways that keep the text on this machine may answer.` and the field `local_only: bool = False`.

- [ ] **Step 3: `provider.py`.** Remove `"local_only"` from `_REQUEST_KEYS`; delete the `local_only` field and its comment from `Request`; delete these lines in `parse_request`:

```python
    local_only = data.get("local_only", False)
    if not isinstance(local_only, bool):
        raise _fail("local_only must be true or false")
```

return `Request(text, questions, None if min_confidence is None else float(min_confidence), trace)`, and in `answer` call:

```python
        result = strategy.run(tuple(models), DecisionRequest(request.text, request.questions, request.min_confidence))
```

- [ ] **Step 4: `strategy.py`.** Delete the `LOCAL_ONLY_MODELS` line. In `run`:

```python
    names = tuple(models)
```

and the skip condition becomes:

```python
        if gateway is None or not gateway.available():
```

- [ ] **Step 5: `router_engine.py`.** In `ask`, remove `, local_only=False` from the `DecisionRequest(...)` call.

- [ ] **Step 6: `README.md`.** Delete the sentence `` `local_only: true` asks only `laya`. `` (it spans two lines in "Decision question agents").

- [ ] **Step 7: Run** from `apps/legion`: `tests/test_decision_contract.py tests/test_decision_provider.py tests/test_decision_strategy.py tests/test_router_engine.py`. Expected: all pass.

---

### Task 3: Ember wording

**Files:**
- Modify under `apps/ember/src`: `utils/analytics/usageFormat.ts`, `features/chat/components/UsageChip.vue`, `features/chat/components/TriageQuestionModal.vue`, `features/chat/stores/chat.ts`, `features/agents/components/AgentCard.vue`, `features/agents/AgentsView.vue`, `features/agents/api/AgentsClient.ts`
- Modify: `apps/portcullis/README.md`
- Test: `features/chat/components/UsageChip.test.ts`, `MessageList.test.ts`, `features/agents/AgentsView.test.ts`

The Router card still says "Laya English → typed-decisions", which is wrong since Part 1: the card's model line already shows the Router's own model.

- [ ] **Step 1: Tests.**

`UsageChip.test.ts`: rename `names the Triage Assistant as a local model, with the time` to `names the Triage Assistant, with the time`; expect `"Triage Assistant · 0.8 s"`; the "Run as" value is `"Asked the Triage Assistant directly, not through Ember"`.

`MessageList.test.ts`: rename `says a local model answered it, not a direct tool call` to `says the Triage Assistant answered it, not a direct tool call`; expect `"Triage Assistant · 0.8 s"`.

`AgentsView.test.ts`, test `shows the internal Router even while disabled...`: the fixture's `decision` becomes `{ choose_agent: true, choose_tier: true, fallback_available: false }`, and the `"Jev fallback"` expectation becomes two:

```ts
    expect(cards(wrapper)[0].text()).toContain("Fallback unavailable.");
    expect(cards(wrapper)[0].text()).not.toContain("Laya");
```

- [ ] **Step 2: Text.**

`usageFormat.ts`: the triage line becomes

```ts
    return ["Triage Assistant", m.duration_s !== undefined ? formatDuration(m.duration_s) : ""]
```

and the comment `A triage answer came from the local Triage Assistant,` becomes `A triage answer came from the Triage Assistant,`.

`UsageChip.vue`: the value becomes `"Asked the Triage Assistant directly, not through Ember"`.

`TriageQuestionModal.vue` and `chat.ts`: in the comments replace `Triage Assistant (Laya)` with `Triage Assistant`.

`AgentCard.vue`: delete the line `Laya English → typed-decisions<span v-if="agent.decision?.fallback"> → Jev fallback</span>.`

`AgentsView.vue`: delete the line `Laya English → typed-decisions<span v-if="opened.decision?.fallback"> → Jev fallback</span>.`

`AgentsClient.ts`: the `decision` type becomes

```ts
  decision?: { choose_agent?: boolean; choose_tier?: boolean; fallback_available?: boolean; deadline_seconds?: number;
    local_status?: string } | null;
```

- [ ] **Step 3: `apps/portcullis/README.md`.** Replace the "Triage strategy" section's body with:

```markdown
Triage and ticket questions go to Legion's `triage-assistant` agent, which asks its own model list in order
(edited in Legion Admin). Their text can therefore reach any model on that list, cloud ones included; text the
secret check marks confidential goes only to trusted models. The retired database preference and migration `0026`
remain for schema/data history; the application no longer reads that preference.
```

In the `/api/triage/ask` row replace `` `422` when Laya refuses the question `` with `` `422` when the Triage Assistant refuses the question ``.

- [ ] **Step 4: Run** from `apps/ember`: `CI=1 pnpm exec vitest run src/features/chat/components/UsageChip.test.ts src/features/chat/components/MessageList.test.ts src/features/agents/AgentsView.test.ts src/features/agents/components/AgentCard.test.ts src/utils/analytics/usageFormat.test.ts && pnpm exec vue-tsc -b`. Expected: all pass, no type error.

---

### Task 4: Commit, installer and publish

- [ ] **Step 1: Commit.**

```bash
git add apps/stronghold apps/legion apps/ember apps/portcullis/README.md
git commit -m "feat: triage follows the Triage Assistant's model list"
```

End the commit message with the attribution line given in the session.

- [ ] **Step 2: Ask the user** before building and publishing. The publish also carries Part 1, the PDF page auto-attach and the log link text.

- [ ] **Step 3: On a yes**, from `apps/ember`: `pnpm run release`, then `cp src-tauri/target/release/ember.exe ../../releases/Ember.exe`; from the repository root: `python tools/publish_live.py`.

- [ ] **Step 4: Tell the user** the server needs `git pull` and `docker compose up -d --build`, and that Legion, Legion Admin, Stronghold and Ember all change.
