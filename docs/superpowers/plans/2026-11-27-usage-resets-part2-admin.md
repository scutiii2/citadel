# Usage resets, Part 2: Stronghold Admin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task, in one
> session. Steps use checkbox (`- [ ]`) syntax for tracking. No subagent review, no commit per task.

**Goal:** Stronghold Admin lets a settings manager send free resets, reset usage, boost limits, remove an account's
resets and boosts, and set the share of cached input that counts toward limits.

**Architecture:** Pure form rules live in `utils/allowance.ts`; `api/UsageAllowanceClient.ts` calls the Part 1 routes;
one drawer (`AllowanceDrawer`) serves the three actions and one section (`AccountAllowances`) sits in the account drawer.
The only backend change is `is_active` on `/api/admin/usage`, so a confirmation can count enabled accounts.

**Tech Stack:** Vue 3 + TypeScript, `@citadel/ui`, Vitest, Playwright (installed Chrome, fake API); FastAPI for the one
Portcullis field.

**Spec:** `docs/superpowers/specs/2026-11-27-usage-resets-and-savings-design.md` (section "Stronghold Admin").

## Global Constraints

- Shown only with `settings.manage`: the three header buttons and the account drawer's section.
- Button names: **Send resets**, **Reset usage**, **Boost limits**. Settings field label:
  **Share of cached input counted toward limits (0 to 1)**.
- 1 to 20 resets per send; boost 1 to 1000 percent; expiry and end must be in the future.
- **Reset usage**, and any action sent to all users, asks in a `ConfirmModal` that names the number of accounts.
- "All users" means the enabled accounts.
- Anything opened from the panel is a `RecordDrawer`; only `ConfirmModal` is a modal. No checkboxes: `ToggleSwitch`.
- Radius only through `--radius-*`, colour only through tokens. No reduced-motion code.
- Out of scope here: Ember (Part 3) and the other token savings (Part 4).
- Admin tests: `cd apps/stronghold_admin && pnpm exec vitest run <files>`.

## Files

| File (under `apps/stronghold_admin/src` unless said) | Responsibility |
|---|---|
| `apps/portcullis/src/routes/usage.py` | `is_active` on every account row |
| `api/UsageAllowanceClient.ts` (new) | the five allowance calls and their types |
| `api/UsageClient.ts` | `AccountUsage.is_active` |
| `api/UsageSettingsClient.ts`, `views/UsageSettingsView.vue` | the cached-input field |
| `utils/allowance.ts` (new) | form state, checks, texts, request bodies |
| `components/usage/RecipientPicker.vue` (new) | all users, or switched-on accounts with search |
| `components/usage/AllowanceDrawer.vue` (new) | the three action forms, confirm and discard |
| `components/usage/AccountAllowances.vue` (new) | one account's resets and boosts, Remove and End |
| `views/UsageView.vue` | header buttons, drawers, result message |
| `apps/stronghold_admin/e2e/fakeApi.ts`, `e2e/allowances.spec.ts` | the flows in a real browser |

---

### Task 1: Portcullis says which accounts are enabled

**Files:** Modify `apps/portcullis/src/routes/usage.py`, `apps/portcullis/tests/test_admin_usage.py`.

**Interfaces — Produces:** each row of `GET /api/admin/usage` has `is_active: bool`.

- [ ] **Step 1: Add the failing test** to `tests/test_admin_usage.py`, after
  `test_summary_lists_every_account_with_zero_for_those_that_used_nothing`:

```python
def test_summary_says_which_accounts_are_enabled(client, accounts, upstream):
    assert client.patch(f"/api/admin/accounts/{accounts['bob']}", json={"is_active": False}).status_code == 200

    rows = client.get("/api/admin/usage").json()

    assert {r["username"]: r["is_active"] for r in rows} == {"alice": True, "bob": False, "empty": True, "root": True}
```

- [ ] **Step 2:** Run in `apps/portcullis`:
  `UV_CACHE_DIR=D:/User/.uv-cache UV_LINK_MODE=copy uv run python -m pytest -q tests/test_admin_usage.py`.
  Expected: FAIL, `KeyError: 'is_active'`.
- [ ] **Step 3: Implement** in `all_usage` of `routes/usage.py`, replacing the `rows.append(...)` statement:

```python
        rows.append({"account_id": account.id, "username": account.username, "is_active": account.is_active,
                     "tokens": entry.get("tokens", 0), "turns": entry.get("turns", 0),
                     "last_used_at": entry.get("last_used_at")})
```

- [ ] **Step 4:** Run the same command. Expected: PASS.

---

### Task 2: Client calls and the cached-input setting

**Files:** Create `api/UsageAllowanceClient.ts`, `api/UsageAllowanceClient.test.ts`. Modify `api/UsageClient.ts`,
`api/UsageSettingsClient.ts`, `views/UsageSettingsView.vue`, `views/UsageSettingsView.test.ts`,
`views/UsageView.test.ts`.

**Interfaces — Produces:** `usageAllowanceClient.list/grant/clear/boost/removeReset/removeBoost`; types `WindowName`,
`ResetKind`, `FreeReset`, `LimitBoost`, `AccountAllowance`, `Recipients`, `AllowanceResult`; `AccountUsage.is_active`.

- [ ] **Step 1: Write the failing tests.**

`api/UsageAllowanceClient.test.ts`:

```ts
import { beforeEach, expect, it, vi } from "vitest";
import { apiRequest } from "./http";
import { usageAllowanceClient } from "./UsageAllowanceClient";

vi.mock("./http", () => ({ apiRequest: vi.fn() }));
beforeEach(() => vi.clearAllMocks());

it("calls the allowance routes with the recipients and fields", async () => {
  await usageAllowanceClient.list();
  await usageAllowanceClient.grant({ all: true, kind: "both", count: 2 });
  await usageAllowanceClient.clear({ account_ids: [2], windows: ["weekly"] });
  await usageAllowanceClient.boost({ account_ids: [2], windows: ["six_hour"], percent: 50, ends_at: "2099-01-01T00:00:00.000Z" });
  await usageAllowanceClient.removeReset(2, "r_1");
  await usageAllowanceClient.removeBoost(2, "b_1");

  expect(vi.mocked(apiRequest).mock.calls).toEqual([
    ["GET", "/api/admin/usage-allowances"],
    ["POST", "/api/admin/usage-allowances/resets", { all: true, kind: "both", count: 2 }],
    ["POST", "/api/admin/usage-allowances/clear", { account_ids: [2], windows: ["weekly"] }],
    ["POST", "/api/admin/usage-allowances/boosts", { account_ids: [2], windows: ["six_hour"], percent: 50, ends_at: "2099-01-01T00:00:00.000Z" }],
    ["DELETE", "/api/admin/usage-allowances/2/resets/r_1"],
    ["DELETE", "/api/admin/usage-allowances/2/boosts/b_1"],
  ]);
});
```

In `views/UsageSettingsView.test.ts`: add `cached_token_weight: 0.1` to `SETTINGS.usage` and to the expected object of
"sends only the limits when only a limit changed", and add:

```ts
  it("edits the share of cached input that counts", async () => {
    const send = vi.spyOn(usageSettingsClient, "save").mockResolvedValue(SETTINGS);
    const wrapper = await mounted();
    expect(wrapper.text()).toContain("Share of cached input counted toward limits (0 to 1)");
    await wrapper.get('[data-test="cached_token_weight"]').setValue("0.25");
    await wrapper.get('[data-test="save"]').trigger("click");
    await flushPromises();
    expect(send.mock.calls[0]![0].usage?.cached_token_weight).toBe(0.25);
    wrapper.unmount();
  });
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/api/UsageAllowanceClient.test.ts src/views/UsageSettingsView.test.ts`.
  Expected: FAIL.
- [ ] **Step 3: Implement.**

`api/UsageAllowanceClient.ts`:

```ts
import { apiRequest } from "./http";

export type WindowName = "six_hour" | "weekly";
export type ResetKind = WindowName | "both";

/** An unused free reset. Times are naive UTC. */
export interface FreeReset {
  id: string;
  kind: ResetKind;
  granted_at: string;
  expires_at: string | null;
}

/** A raise of the limits until `ends_at` (naive UTC). */
export interface LimitBoost {
  id: string;
  windows: WindowName[];
  percent: number;
  granted_at: string;
  ends_at: string;
}

export interface AccountAllowance {
  account_id: number;
  username: string;
  auto_use: boolean;
  resets: FreeReset[];
  boosts: LimitBoost[];
}

/** Every enabled account, or the ones named. */
export type Recipients = { all: true } | { account_ids: number[] };

export interface AllowanceResult {
  done: number;
  /** Usernames nothing was done for. */
  failed: string[];
}

const BASE = "/api/admin/usage-allowances";

/** portcullis's allowance routes (settings.manage). Send times as ISO text with a zone. */
export const usageAllowanceClient = {
  list: () => apiRequest<AccountAllowance[]>("GET", BASE),
  grant: (body: Recipients & { kind: ResetKind; count: number; expires_at?: string }) =>
    apiRequest<AllowanceResult>("POST", `${BASE}/resets`, body),
  clear: (body: Recipients & { windows: WindowName[] }) => apiRequest<AllowanceResult>("POST", `${BASE}/clear`, body),
  boost: (body: Recipients & { windows: WindowName[]; percent: number; ends_at: string }) =>
    apiRequest<AllowanceResult>("POST", `${BASE}/boosts`, body),
  removeReset: (accountId: number, id: string) => apiRequest<void>("DELETE", `${BASE}/${accountId}/resets/${id}`),
  removeBoost: (accountId: number, id: string) => apiRequest<void>("DELETE", `${BASE}/${accountId}/boosts/${id}`),
};
```

`api/UsageClient.ts`, replace the `AccountUsage` line:

```ts
export interface AccountUsage { account_id: number; username: string; is_active: boolean; tokens: number; turns: number; last_used_at: string | null; }
```

`views/UsageView.test.ts`: add `is_active: true, ` after `username` in the three objects of `users`.

`api/UsageSettingsClient.ts`, in `UsageLimits` after `auto_summarize_ratio`:

```ts
  cached_token_weight: number;
```

`views/UsageSettingsView.vue`, in `LIMITS` after the `auto_summarize_ratio` entry:

```ts
  { key: "cached_token_weight", label: "Share of cached input counted toward limits (0 to 1)", help: "A model re-reads earlier text from its cache at a lower price. 0.1 counts a tenth of it, 1 counts all of it. Reports still show every token.", step: "0.05" },
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/api/UsageAllowanceClient.test.ts src/views/UsageSettingsView.test.ts`.
  Expected: PASS.

---

### Task 3: The form rules

**Files:** Create `utils/allowance.ts`, `utils/allowance.test.ts`.

**Interfaces — Consumes:** Task 2. **Produces:** `AllowanceAction`, `AllowanceForm`, `AllowanceOutcome`,
`ACTION_LABELS`, `KIND_OPTIONS`, `RESET_TITLES`, `blankForm()`, `windowsLabel(windows)`, `formProblem(action, form, now?)`,
`needsConfirm(action, form)`, `confirmText(action, form, enabled)`, `resultMessage(action, result)`,
`sendAllowance(action, form)`.

- [ ] **Step 1: Write the failing tests** (`utils/allowance.test.ts`)

```ts
import { afterEach, describe, expect, it, vi } from "vitest";
import { usageAllowanceClient } from "../api/UsageAllowanceClient";
import { blankForm, confirmText, formProblem, needsConfirm, resultMessage, sendAllowance, type AllowanceForm } from "./allowance";

const NOW = Date.parse("2026-03-15T10:00:00Z");
const LATER = "2099-01-01T00:00";
const EARLIER = "2000-01-01T00:00";
const chosen = (extra: Partial<AllowanceForm> = {}): AllowanceForm => ({ ...blankForm(), ids: [2], ...extra });
afterEach(() => vi.restoreAllMocks());

describe("formProblem", () => {
  it("asks for a recipient", () => {
    expect(formProblem("clear", blankForm(), NOW)).toContain("at least one user");
    expect(formProblem("clear", { ...blankForm(), all: true }, NOW)).toBe("");
  });
  it("keeps the reset count from 1 to 20", () => {
    for (const count of [0, 21, 1.5, ""]) expect(formProblem("resets", chosen({ count }), NOW)).toContain("1 to 20");
    expect(formProblem("resets", chosen({ count: 20 }), NOW)).toBe("");
  });
  it("needs a boost percent and a future end", () => {
    for (const percent of [0, 1001]) expect(formProblem("boost", chosen({ percent, until: LATER }), NOW)).toContain("1 to 1000");
    expect(formProblem("boost", chosen(), NOW)).toContain("ends");
    expect(formProblem("boost", chosen({ until: EARLIER }), NOW)).toContain("in the future");
    expect(formProblem("boost", chosen({ until: LATER }), NOW)).toBe("");
  });
  it("allows no expiry but not a past one", () => {
    expect(formProblem("resets", chosen(), NOW)).toBe("");
    expect(formProblem("resets", chosen({ until: EARLIER }), NOW)).toContain("expiry must be in the future");
  });
});

describe("confirmation", () => {
  it("is asked for a usage reset and for all users", () => {
    expect(needsConfirm("clear", chosen())).toBe(true);
    expect(needsConfirm("resets", chosen())).toBe(false);
    expect(needsConfirm("resets", chosen({ all: true }))).toBe(true);
  });
  it("names the number of accounts", () => {
    expect(confirmText("resets", chosen({ all: true, count: 2, windows: "both" }), 5))
      .toBe("Send 2 free 6-hour and weekly resets to all 5 enabled accounts?");
    expect(confirmText("clear", chosen({ windows: "weekly" }), 5))
      .toBe("Reset weekly usage of 1 account? This cannot be undone.");
    expect(confirmText("boost", chosen(), 5)).toBe("Boost 6-hour limits by 50% for 1 account?");
  });
});

it("says how many accounts were done and names the others", () => {
  expect(resultMessage("clear", { done: 2, failed: [] })).toEqual({ kind: "ok", text: "Usage reset for 2 accounts." });
  expect(resultMessage("resets", { done: 1, failed: ["bob"] }))
    .toEqual({ kind: "warning", text: "Resets sent to 1 account. Not done for: bob." });
  expect(resultMessage("boost", { done: 0, failed: ["bob"] }).kind).toBe("error");
});

it("builds each request body", async () => {
  const result = { done: 1, failed: [] };
  const grant = vi.spyOn(usageAllowanceClient, "grant").mockResolvedValue(result);
  const clear = vi.spyOn(usageAllowanceClient, "clear").mockResolvedValue(result);
  const boost = vi.spyOn(usageAllowanceClient, "boost").mockResolvedValue(result);
  const iso = new Date(LATER).toISOString();

  await sendAllowance("resets", chosen({ all: true, windows: "weekly", count: "3", until: LATER }));
  await sendAllowance("resets", chosen());
  await sendAllowance("clear", chosen({ windows: "both" }));
  await sendAllowance("boost", chosen({ percent: "20", until: LATER }));

  expect(grant.mock.calls).toEqual([
    [{ all: true, kind: "weekly", count: 3, expires_at: iso }],
    [{ account_ids: [2], kind: "six_hour", count: 1 }],
  ]);
  expect(clear).toHaveBeenCalledWith({ account_ids: [2], windows: ["six_hour", "weekly"] });
  expect(boost).toHaveBeenCalledWith({ account_ids: [2], windows: ["six_hour"], percent: 20, ends_at: iso });
});
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/utils/allowance.test.ts`. Expected: FAIL, module missing.
- [ ] **Step 3: Implement** `utils/allowance.ts`

```ts
/** The three allowance actions of the Usage page: their form, its checks, the texts and the request. */
import {
  usageAllowanceClient, type AllowanceResult, type Recipients, type ResetKind, type WindowName,
} from "../api/UsageAllowanceClient";

export type AllowanceAction = "resets" | "clear" | "boost";

export interface AllowanceForm {
  all: boolean;
  ids: number[];
  /** The reset kind, or the windows a reset of usage or a boost covers. */
  windows: ResetKind;
  /** Number fields hold text while empty. */
  count: number | string;
  percent: number | string;
  /** A `datetime-local` value (local time): the expiry of a reset, or the end of a boost. */
  until: string;
}

export interface AllowanceOutcome {
  kind: "ok" | "warning" | "error";
  text: string;
}

export const ACTION_LABELS: Record<AllowanceAction, string> = {
  resets: "Send resets", clear: "Reset usage", boost: "Boost limits",
};
export const KIND_OPTIONS: { value: ResetKind; label: string }[] = [
  { value: "six_hour", label: "6 hours" }, { value: "weekly", label: "Week" }, { value: "both", label: "Both" },
];
export const RESET_TITLES: Record<ResetKind, string> = {
  six_hour: "6-hour reset", weekly: "Weekly reset", both: "6-hour and weekly reset",
};
const WORDS: Record<ResetKind, string> = { six_hour: "6-hour", weekly: "weekly", both: "6-hour and weekly" };
const DONE: Record<AllowanceAction, string> = {
  resets: "Resets sent to", clear: "Usage reset for", boost: "Limits boosted for",
};

export const blankForm = (): AllowanceForm => ({ all: false, ids: [], windows: "six_hour", count: 1, percent: 50, until: "" });

export const windowsLabel = (windows: WindowName[]): string => windows.map((name) => WORDS[name]).join(" and ");

const windowsOf = (kind: ResetKind): WindowName[] => (kind === "both" ? ["six_hour", "weekly"] : [kind]);

const accountsText = (count: number): string => `${count} account${count === 1 ? "" : "s"}`;

function whole(value: number | string, max: number): boolean {
  const n = Number(value);
  return value !== "" && Number.isInteger(n) && n >= 1 && n <= max;
}

/** Why the form cannot be sent yet, or "". */
export function formProblem(action: AllowanceAction, form: AllowanceForm, now = Date.now()): string {
  if (!form.all && !form.ids.length) return "Choose at least one user.";
  if (action === "resets" && !whole(form.count, 20)) return "Send 1 to 20 resets.";
  if (action === "boost" && !whole(form.percent, 1000)) return "Boost by 1 to 1000 percent.";
  if (action === "boost" && !form.until) return "Choose when the boost ends.";
  if (action !== "clear" && form.until && !(new Date(form.until).getTime() > now)) {
    return action === "boost" ? "The end must be in the future." : "The expiry must be in the future.";
  }
  return "";
}

export const needsConfirm = (action: AllowanceAction, form: AllowanceForm): boolean => action === "clear" || form.all;

export function confirmText(action: AllowanceAction, form: AllowanceForm, enabled: number): string {
  const who = form.all ? `all ${enabled} enabled account${enabled === 1 ? "" : "s"}` : accountsText(form.ids.length);
  const words = WORDS[form.windows];
  if (action === "resets") return `Send ${form.count} free ${words} reset${Number(form.count) === 1 ? "" : "s"} to ${who}?`;
  if (action === "clear") return `Reset ${words} usage of ${who}? This cannot be undone.`;
  return `Boost ${words} limits by ${form.percent}% for ${who}?`;
}

export function resultMessage(action: AllowanceAction, { done, failed }: AllowanceResult): AllowanceOutcome {
  const text = `${DONE[action]} ${accountsText(done)}.`;
  if (!failed.length) return { kind: "ok", text };
  return { kind: done ? "warning" : "error", text: `${text} Not done for: ${failed.join(", ")}.` };
}

export function sendAllowance(action: AllowanceAction, form: AllowanceForm): Promise<AllowanceResult> {
  const to: Recipients = form.all ? { all: true } : { account_ids: form.ids };
  const windows = windowsOf(form.windows);
  const until = form.until ? new Date(form.until).toISOString() : "";
  if (action === "clear") return usageAllowanceClient.clear({ ...to, windows });
  if (action === "boost") return usageAllowanceClient.boost({ ...to, windows, percent: Number(form.percent), ends_at: until });
  return usageAllowanceClient.grant({
    ...to, kind: form.windows, count: Number(form.count), ...(until ? { expires_at: until } : {}),
  });
}
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/utils/allowance.test.ts`. Expected: PASS.

---

### Task 4: The recipients and the action drawer

**Files:** Create `components/usage/RecipientPicker.vue`, `components/usage/AllowanceDrawer.vue`,
`components/usage/AllowanceDrawer.test.ts`.

**Interfaces — Consumes:** Tasks 2 and 3. **Produces:** `<AllowanceDrawer :action :accounts :fallback-focus>` emitting
`close` and `done(outcome: AllowanceOutcome)`.

- [ ] **Step 1: Write the failing tests** (`components/usage/AllowanceDrawer.test.ts`)

```ts
import { ConfirmModal } from "@citadel/ui";
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { usageAllowanceClient } from "../../api/UsageAllowanceClient";
import type { AllowanceAction } from "../../utils/allowance";
import AllowanceDrawer from "./AllowanceDrawer.vue";

const accounts = [
  { account_id: 2, username: "alice", is_active: true, tokens: 0, turns: 0, last_used_at: null },
  { account_id: 3, username: "bob", is_active: false, tokens: 0, turns: 0, last_used_at: null },
];
beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close ??= function () { this.removeAttribute("open"); };
});
const grant = () => vi.mocked(usageAllowanceClient.grant);
const clear = () => vi.mocked(usageAllowanceClient.clear);
beforeEach(() => {
  vi.spyOn(usageAllowanceClient, "grant").mockResolvedValue({ done: 1, failed: [] });
  vi.spyOn(usageAllowanceClient, "clear").mockResolvedValue({ done: 1, failed: [] });
});
let wrapper: ReturnType<typeof show>;
afterEach(() => { wrapper?.unmount(); vi.restoreAllMocks(); });

const show = (action: AllowanceAction) => mount(AllowanceDrawer, { props: { action, accounts }, attachTo: document.body });
const asking = () => wrapper.findAllComponents(ConfirmModal).find((modal) => modal.props("open"));
const send = () => wrapper.get('[data-test="send"]');
const choose = (id: number) => wrapper.get(`[data-test="recipient-${id}"]`).setValue(true);
const everyone = () => wrapper.findAll("button").find((button) => button.text() === "All users")!.trigger("click");
const cancel = () => wrapper.get(".drawer-footer .chip").trigger("click");

it("sends to the chosen accounts without asking", async () => {
  wrapper = show("resets");
  expect(send().attributes("disabled")).toBeDefined();
  await choose(2);
  await send().trigger("click");
  await flushPromises();
  expect(grant()).toHaveBeenCalledWith({ account_ids: [2], kind: "six_hour", count: 1 });
  expect(wrapper.emitted("done")).toEqual([[{ kind: "ok", text: "Resets sent to 1 account." }]]);
});

it("asks before all users and names the enabled accounts", async () => {
  wrapper = show("resets");
  await everyone();
  await send().trigger("click");
  expect(asking()!.props("message")).toContain("all 1 enabled account?");
  expect(grant()).not.toHaveBeenCalled();
  asking()!.vm.$emit("confirm");
  await flushPromises();
  expect(grant()).toHaveBeenCalledWith({ all: true, kind: "six_hour", count: 1 });
});

it("always asks before resetting usage, and dismissing sends nothing", async () => {
  wrapper = show("clear");
  await choose(2);
  await send().trigger("click");
  asking()!.vm.$emit("close");
  await flushPromises();
  expect(asking()).toBeUndefined();
  expect(clear()).not.toHaveBeenCalled();
});

it("keeps the form and shows the refusal", async () => {
  grant().mockRejectedValueOnce(new Error("An account does not exist."));
  wrapper = show("resets");
  await choose(2);
  await send().trigger("click");
  await flushPromises();
  expect(wrapper.get('[role="alert"]').text()).toContain("does not exist");
  expect(wrapper.emitted("done")).toBeUndefined();
  expect((wrapper.get('[data-test="recipient-2"]').element as HTMLInputElement).checked).toBe(true);
});

it("closes an untouched form at once and asks before discarding a changed one", async () => {
  wrapper = show("boost");
  await cancel();
  expect(wrapper.emitted("close")).toHaveLength(1);
  await choose(2);
  await cancel();
  expect(wrapper.emitted("close")).toHaveLength(1);
  expect(asking()!.props("title")).toBe("Discard changes?");
  asking()!.vm.$emit("confirm");
  expect(wrapper.emitted("close")).toHaveLength(2);
});

it("starts blank each time it opens", async () => {
  wrapper = show("resets");
  await choose(2);
  await wrapper.setProps({ action: null });
  await wrapper.setProps({ action: "resets" });
  expect((wrapper.get('[data-test="recipient-2"]').element as HTMLInputElement).checked).toBe(false);
});
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/components/usage/AllowanceDrawer.test.ts`. Expected: FAIL, missing.
- [ ] **Step 3: Implement.**

`components/usage/RecipientPicker.vue`:

```vue
<script setup lang="ts">
import { AdminSearch, ToggleSwitch } from "@citadel/ui";
import { computed, ref } from "vue";
import type { AccountUsage } from "../../api/UsageClient";
import SegmentedControl from "../SegmentedControl.vue";

/** Who an action is for: every enabled account, or the ones switched on in the list. */
const props = defineProps<{ accounts: AccountUsage[]; disabled?: boolean }>();
const all = defineModel<boolean>("all", { required: true });
const ids = defineModel<number[]>("ids", { required: true });

const WHO: { value: "selected" | "all"; label: string }[] = [
  { value: "selected", label: "Selected" }, { value: "all", label: "All users" },
];
const who = computed<"selected" | "all">({
  get: () => (all.value ? "all" : "selected"),
  set: (value) => { all.value = value === "all"; },
});
const search = ref("");
const enabled = computed(() => props.accounts.filter((account) => account.is_active).length);
const shown = computed(() => {
  const query = search.value.trim().toLowerCase();
  return props.accounts
    .filter((account) => account.username.toLowerCase().includes(query))
    .sort((a, b) => a.username.localeCompare(b.username));
});

function choose(id: number, event: Event): void {
  const on = (event.target as HTMLInputElement).checked;
  ids.value = on ? [...ids.value, id] : ids.value.filter((other) => other !== id);
}
</script>

<template>
  <fieldset class="recipients" :disabled="disabled">
    <legend>Recipients</legend>
    <SegmentedControl v-model="who" :options="WHO" aria-label="Recipients" />
    <p v-if="all" class="muted">Every enabled account: {{ enabled }}. Accounts created later get nothing.</p>
    <template v-else>
      <AdminSearch v-model="search" label="Search recipients" />
      <p v-if="!shown.length" class="muted">No users match.</p>
      <ul v-else class="list">
        <li v-for="account in shown" :key="account.account_id">
          <ToggleSwitch small :checked="ids.includes(account.account_id)" :data-test="`recipient-${account.account_id}`" @change="choose(account.account_id, $event)">
            {{ account.username }}<span v-if="!account.is_active" class="muted"> (disabled)</span>
          </ToggleSwitch>
        </li>
      </ul>
      <p class="muted" role="status">{{ ids.length }} selected</p>
    </template>
  </fieldset>
</template>

<style scoped>
.recipients { display: grid; gap: 8px; min-width: 0; margin: 0; padding: 0; border: 0; }
legend { margin-bottom: 8px; padding: 0; font-size: 0.9em; font-weight: 600; }
.list { display: grid; max-height: 260px; margin: 0; padding: 4px 10px; overflow: auto; scrollbar-gutter: stable; list-style: none; border: 1px solid var(--border); border-radius: var(--radius-md); }
.list li { display: flex; align-items: center; min-width: 0; min-height: 36px; overflow-wrap: anywhere; }
.muted { margin: 0; color: var(--muted); font-size: 0.85em; }
@media (max-width: 767px) { .list li { min-height: 44px; } }
</style>
```

`components/usage/AllowanceDrawer.vue`:

```vue
<script setup lang="ts">
import { ActionMessage, ConfirmModal, RecordDrawer } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import type { AccountUsage } from "../../api/UsageClient";
import {
  ACTION_LABELS, KIND_OPTIONS, blankForm, confirmText, formProblem, needsConfirm, resultMessage, sendAllowance,
  type AllowanceAction, type AllowanceOutcome,
} from "../../utils/allowance";
import { errorMessage } from "../../utils/errors";
import SegmentedControl from "../SegmentedControl.vue";
import RecipientPicker from "./RecipientPicker.vue";

/** One drawer for the three actions. A usage reset, and anything for all users, is confirmed first. */
const props = defineProps<{ action: AllowanceAction | null; accounts: AccountUsage[]; fallbackFocus?: () => void }>();
const emit = defineEmits<{ close: []; done: [outcome: AllowanceOutcome] }>();

/** Kept while the drawer closes, so its title and fields do not change under the reader. */
const shown = ref<AllowanceAction>("resets");
const form = ref(blankForm());
const busy = ref(false);
const error = ref("");
const asking = ref<"send" | "discard" | null>(null);
let run = 0; // a reply for a drawer that has since closed is dropped

watch(() => props.action, (action) => {
  run += 1;
  asking.value = null;
  busy.value = false;
  if (!action) return;
  shown.value = action;
  form.value = blankForm();
  error.value = "";
}, { immediate: true });

const enabled = computed(() => props.accounts.filter((account) => account.is_active).length);
const problem = computed(() => formProblem(shown.value, form.value));
const dirty = computed(() => JSON.stringify(form.value) !== JSON.stringify(blankForm()));

async function send(): Promise<void> {
  asking.value = null;
  const mine = (run += 1);
  const action = shown.value;
  busy.value = true;
  error.value = "";
  try {
    const result = await sendAllowance(action, form.value);
    if (mine === run) emit("done", resultMessage(action, result));
  } catch (err) {
    if (mine === run) error.value = errorMessage(err);
  } finally {
    if (mine === run) busy.value = false;
  }
}

function submit(): void {
  if (busy.value || asking.value) return;
  // Checked again here: a date that was ahead may have passed while the drawer was open.
  const wrong = formProblem(shown.value, form.value);
  if (wrong) { error.value = wrong; return; }
  if (needsConfirm(shown.value, form.value)) asking.value = "send";
  else void send();
}

function requestClose(): void {
  if (busy.value) return;
  if (dirty.value) asking.value = "discard";
  else emit("close");
}

function confirmed(): void {
  if (asking.value === "send") { void send(); return; }
  asking.value = null;
  emit("close");
}
</script>

<template>
  <RecordDrawer :open="action !== null" :title="ACTION_LABELS[shown]" :busy="busy" :note="problem" :fallback-focus="fallbackFocus" @close="requestClose">
    <div class="allowance-form">
      <ActionMessage v-if="error" kind="error" :text="error" />
      <RecipientPicker v-model:all="form.all" v-model:ids="form.ids" :accounts="accounts" :disabled="busy" />
      <fieldset class="fields" :disabled="busy">
        <SegmentedControl v-model="form.windows" :options="KIND_OPTIONS" :label="shown === 'resets' ? 'Reset kind' : 'Windows'" />
        <label v-if="shown === 'resets'">Resets per account
          <input v-model="form.count" type="number" min="1" max="20" step="1" data-test="count" />
        </label>
        <label v-if="shown === 'boost'">Boost (percent)
          <input v-model="form.percent" type="number" min="1" max="1000" step="1" data-test="percent" />
        </label>
        <label v-if="shown !== 'clear'">{{ shown === "boost" ? "Ends" : "Expires (optional)" }}
          <input v-model="form.until" type="datetime-local" data-test="until" />
        </label>
        <p v-if="shown === 'resets'" class="muted">An account holds at most 100 unused resets; one at the limit is skipped.</p>
        <p v-if="shown === 'clear'" class="muted">Sets the chosen windows to zero now. Usage reports keep every record, and no free reset is spent.</p>
        <p v-if="shown === 'boost'" class="muted">When several boosts are active, the highest applies. An unlimited window stays unlimited.</p>
      </fieldset>
    </div>
    <template #footer>
      <button type="button" class="chip" :disabled="busy" @click="requestClose">Cancel</button>
      <button type="button" class="primary" data-test="send" :disabled="busy || !!problem" :aria-busy="busy" @click="submit">{{ ACTION_LABELS[shown] }}</button>
    </template>
  </RecordDrawer>
  <ConfirmModal
    :open="asking !== null"
    :title="asking === 'discard' ? 'Discard changes?' : `${ACTION_LABELS[shown]}?`"
    :message="asking === 'discard' ? 'Your changes will be lost.' : confirmText(shown, form, enabled)"
    :confirm-label="asking === 'discard' ? 'Discard changes' : ACTION_LABELS[shown]"
    :danger="asking === 'send' && shown === 'clear'"
    @confirm="confirmed"
    @close="asking = null"
  />
</template>

<style scoped>
.allowance-form { display: grid; gap: 18px; padding-top: 12px; }
.fields { display: grid; gap: 12px; min-width: 0; margin: 0; padding: 0; border: 0; }
.fields label { display: grid; gap: 4px; font-size: 0.9em; font-weight: 600; }
.fields input { width: 100%; min-width: 0; min-height: 44px; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); font: inherit; font-weight: 400; }
.fields input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.muted { margin: 0; color: var(--muted); font-size: 0.85em; }
</style>
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/components/usage/AllowanceDrawer.test.ts`. Expected: PASS.

---

### Task 5: An account's resets and boosts

**Files:** Create `components/usage/AccountAllowances.vue`, `components/usage/AccountAllowances.test.ts`.

**Interfaces — Consumes:** Tasks 2 and 3. **Produces:** `<AccountAllowances :account-id :username>` emitting `changed`.

- [ ] **Step 1: Write the failing tests** (`components/usage/AccountAllowances.test.ts`)

```ts
import { ConfirmModal } from "@citadel/ui";
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { usageAllowanceClient, type AccountAllowance } from "../../api/UsageAllowanceClient";
import AccountAllowances from "./AccountAllowances.vue";

const ALICE: AccountAllowance = {
  account_id: 2, username: "alice", auto_use: false,
  resets: [{ id: "r_1", kind: "both", granted_at: "2026-03-01T00:00:00", expires_at: null }],
  boosts: [{ id: "b_1", windows: ["weekly"], percent: 50, granted_at: "2026-03-01T00:00:00", ends_at: "2099-01-01T00:00:00" }],
};
beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close ??= function () { this.removeAttribute("open"); };
});
const list = () => vi.mocked(usageAllowanceClient.list);
beforeEach(() => {
  vi.spyOn(usageAllowanceClient, "list").mockResolvedValue([ALICE]);
  vi.spyOn(usageAllowanceClient, "removeReset").mockResolvedValue(undefined);
  vi.spyOn(usageAllowanceClient, "removeBoost").mockResolvedValue(undefined);
});
let wrapper: Awaited<ReturnType<typeof show>>;
afterEach(() => { wrapper?.unmount(); vi.restoreAllMocks(); });

async function show(accountId = 2) {
  const mounted = mount(AccountAllowances, { props: { accountId, username: "alice" }, attachTo: document.body });
  await flushPromises();
  return mounted;
}
const asking = () => wrapper.findAllComponents(ConfirmModal).find((modal) => modal.props("open"));

it("lists the unused resets and active boosts", async () => {
  wrapper = await show();
  expect(wrapper.text()).toContain("6-hour and weekly reset");
  expect(wrapper.text()).toContain("no expiry");
  expect(wrapper.text()).toContain("+50% weekly");
});

it("removes a reset after asking, then reads the list again", async () => {
  wrapper = await show();
  await wrapper.get('[data-test="remove-reset"]').trigger("click");
  expect(usageAllowanceClient.removeReset).not.toHaveBeenCalled();
  list().mockResolvedValue([{ ...ALICE, resets: [] }]);
  asking()!.vm.$emit("confirm");
  await flushPromises();
  expect(usageAllowanceClient.removeReset).toHaveBeenCalledWith(2, "r_1");
  expect(wrapper.text()).toContain("No unused resets.");
  expect(wrapper.emitted("changed")).toHaveLength(1);
});

it("ends a boost after asking", async () => {
  wrapper = await show();
  await wrapper.get('[data-test="end-boost"]').trigger("click");
  asking()!.vm.$emit("confirm");
  await flushPromises();
  expect(usageAllowanceClient.removeBoost).toHaveBeenCalledWith(2, "b_1");
});

it("shows an account with nothing", async () => {
  wrapper = await show(3);
  expect(wrapper.text()).toContain("No unused resets.");
  expect(wrapper.text()).toContain("No active boosts.");
});

it("offers a retry when the list cannot be read", async () => {
  list().mockRejectedValueOnce(new Error("Down"));
  wrapper = await show();
  expect(wrapper.text()).toContain("Down");
  await wrapper.get('[data-test="allowance-retry"]').trigger("click");
  await flushPromises();
  expect(wrapper.text()).toContain("6-hour and weekly reset");
});

it("says why a removal failed and reads the list again", async () => {
  vi.mocked(usageAllowanceClient.removeReset).mockRejectedValueOnce(new Error("That reset is not available."));
  wrapper = await show();
  await wrapper.get('[data-test="remove-reset"]').trigger("click");
  asking()!.vm.$emit("confirm");
  await flushPromises();
  expect(wrapper.text()).toContain("not available");
  expect(list()).toHaveBeenCalledTimes(2);
  expect(wrapper.emitted("changed")).toBeUndefined();
});
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/components/usage/AccountAllowances.test.ts`. Expected: FAIL, missing.
- [ ] **Step 3: Implement** `components/usage/AccountAllowances.vue`

```vue
<script setup lang="ts">
import { ActionMessage, ConfirmModal } from "@citadel/ui";
import { onBeforeUnmount, onMounted, ref } from "vue";
import { usageAllowanceClient, type AccountAllowance, type FreeReset, type LimitBoost } from "../../api/UsageAllowanceClient";
import { RESET_TITLES, windowsLabel } from "../../utils/allowance";
import { errorMessage, formatUtc } from "../../utils/errors";

/** One account's unused resets and active boosts, each removable after a question. */
const props = defineProps<{ accountId: number; username: string }>();
const emit = defineEmits<{ changed: [] }>();

interface Removal { title: string; message: string; label: string; run: () => Promise<void> }

const allowance = ref<AccountAllowance | null>(null);
const loaded = ref(false);
const loadError = ref("");
const actionError = ref("");
const removal = ref<Removal | null>(null);
const busy = ref(false);
let seq = 0;

async function load(): Promise<void> {
  const mine = (seq += 1);
  loadError.value = "";
  try {
    const all = await usageAllowanceClient.list();
    if (mine !== seq) return;
    allowance.value = all.find((entry) => entry.account_id === props.accountId) ?? null;
    loaded.value = true;
  } catch (err) {
    if (mine === seq) loadError.value = errorMessage(err);
  }
}

function askReset(reset: FreeReset): void {
  removal.value = {
    title: "Remove reset?",
    message: `Remove the unused ${RESET_TITLES[reset.kind].toLowerCase()} of ${props.username}? This cannot be undone.`,
    label: "Remove",
    run: () => usageAllowanceClient.removeReset(props.accountId, reset.id),
  };
}

function askBoost(boost: LimitBoost): void {
  removal.value = {
    title: "End boost?",
    message: `End the +${boost.percent}% ${windowsLabel(boost.windows)} boost of ${props.username} now?`,
    label: "End boost",
    run: () => usageAllowanceClient.removeBoost(props.accountId, boost.id),
  };
}

async function remove(): Promise<void> {
  const chosen = removal.value;
  if (!chosen || busy.value) return;
  busy.value = true;
  actionError.value = "";
  try {
    await chosen.run();
    emit("changed");
  } catch (err) {
    actionError.value = errorMessage(err);
  }
  removal.value = null;
  busy.value = false;
  await load();
}

function dismiss(): void {
  if (!busy.value) removal.value = null;
}

onMounted(load);
onBeforeUnmount(() => { seq += 1; });
</script>

<template>
  <section class="allowances" aria-labelledby="allowances-title">
    <h3 id="allowances-title">Resets and boosts</h3>
    <ActionMessage v-if="actionError" kind="error" :text="actionError" />
    <ActionMessage v-if="loadError" kind="error" :text="`Could not load resets and boosts: ${loadError}`"><button type="button" class="chip" data-test="allowance-retry" @click="load">Retry</button></ActionMessage>
    <p v-else-if="!loaded" class="muted" role="status">Loading resets and boosts…</p>
    <template v-else>
      <h4>Unused resets</h4>
      <p v-if="!allowance?.resets.length" class="muted">No unused resets.</p>
      <ul v-else>
        <li v-for="(reset, index) in allowance.resets" :key="reset.id">
          <span><strong>{{ RESET_TITLES[reset.kind] }}</strong>, {{ reset.expires_at ? `expires ${formatUtc(reset.expires_at)}` : "no expiry" }}</span>
          <button type="button" class="chip danger" data-test="remove-reset" :disabled="busy" :aria-label="`Remove ${RESET_TITLES[reset.kind].toLowerCase()} ${index + 1}`" @click="askReset(reset)">Remove</button>
        </li>
      </ul>
      <h4>Active boosts</h4>
      <p v-if="!allowance?.boosts.length" class="muted">No active boosts.</p>
      <ul v-else>
        <li v-for="(boost, index) in allowance.boosts" :key="boost.id">
          <span><strong>+{{ boost.percent }}% {{ windowsLabel(boost.windows) }}</strong>, until {{ formatUtc(boost.ends_at) }}</span>
          <button type="button" class="chip danger" data-test="end-boost" :disabled="busy" :aria-label="`End boost ${index + 1}`" @click="askBoost(boost)">End</button>
        </li>
      </ul>
    </template>
    <ConfirmModal :open="removal !== null" :title="removal?.title ?? ''" :message="removal?.message ?? ''" :confirm-label="removal?.label" danger :busy="busy" @confirm="remove" @close="dismiss" />
  </section>
</template>

<style scoped>
.allowances { display: grid; gap: 8px; padding-block: 8px 16px; border-bottom: 1px solid var(--border); }
h3, h4 { margin: 0; }
h3 { font-size: 1em; }
h4 { font-size: 0.85em; color: var(--muted); }
ul { display: grid; gap: 6px; max-height: 220px; margin: 0; padding: 0; overflow: auto; scrollbar-gutter: stable; list-style: none; }
li { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-width: 0; font-size: 0.9em; }
li > span { min-width: 0; overflow-wrap: anywhere; }
li > button { flex: none; }
.muted { margin: 0; color: var(--muted); font-size: 0.85em; }
@media (max-width: 767px) { li > button { min-height: 44px; } }
</style>
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/components/usage/AccountAllowances.test.ts`. Expected: PASS.

---

### Task 6: The Usage page

**Files:** Modify `views/UsageView.vue`, `views/UsageView.test.ts`.

**Interfaces — Consumes:** Tasks 4 and 5.

- [ ] **Step 1: Add failing tests** to `views/UsageView.test.ts`.

Imports, beside the others:

```ts
import { usageAllowanceClient } from "../api/UsageAllowanceClient";
import AllowanceDrawer from "../components/usage/AllowanceDrawer.vue";
```

Under the existing `vi.mock` lines:

```ts
vi.mock("../api/UsageAllowanceClient", () => ({ usageAllowanceClient: { list: vi.fn(), grant: vi.fn(), clear: vi.fn(), boost: vi.fn(), removeReset: vi.fn(), removeBoost: vi.fn() } }));
```

At the end:

```ts
function asManager() {
  useAuthStore().account = { id: 1, username: "root", email: "r@example.com", email_verified: true, roles: [], permissions: ["usage.all.view", "settings.manage"] };
  vi.mocked(usageAllowanceClient.list).mockResolvedValue([]);
}

it("shows the allowance actions and section only to a settings manager", async () => {
  await show(); await select("alice");
  expect(wrapper.find('[aria-label="Send resets"]').exists()).toBe(false);
  expect(usageAllowanceClient.list).not.toHaveBeenCalled();
  wrapper.unmount();
  asManager();
  await show(); await select("alice");
  for (const name of ["Send resets", "Reset usage", "Boost limits"]) expect(wrapper.find(`button[aria-label="${name}"]`).exists()).toBe(true);
  expect(usageAllowanceClient.list).toHaveBeenCalledTimes(1);
  expect(wrapper.text()).toContain("No unused resets.");
});

it("opens the chosen action and shows its result", async () => {
  asManager();
  await show();
  await wrapper.get('button[aria-label="Reset usage"]').trigger("click");
  const drawer = wrapper.getComponent(AllowanceDrawer);
  expect(drawer.props("action")).toBe("clear");
  drawer.vm.$emit("done", { kind: "ok", text: "Usage reset for 1 account." });
  await flushPromises();
  expect(drawer.props("action")).toBeNull();
  expect(wrapper.text()).toContain("Usage reset for 1 account.");
});
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/views/UsageView.test.ts`. Expected: the two new tests FAIL.
- [ ] **Step 3: Implement** in `views/UsageView.vue`.

Imports, after the `UsageDetails` import:

```ts
import AccountAllowances from "../components/usage/AccountAllowances.vue";
import AllowanceDrawer from "../components/usage/AllowanceDrawer.vue";
import { ACTION_LABELS, type AllowanceAction, type AllowanceOutcome } from "../utils/allowance";
```

After `const auth = useAuthStore();`:

```ts
const canManage = computed(() => auth.hasPermission("settings.manage"));
const ALLOWANCE_ACTIONS: { id: AllowanceAction; icon: string }[] = [
  { id: "resets", icon: "M20 12v9H4v-9M2 7h20v5H2zM12 21V7M12 7H7.5a2.5 2.5 0 1 1 0-5C11 2 12 7 12 7zM12 7h4.5a2.5 2.5 0 1 0 0-5C13 2 12 7 12 7z" },
  { id: "clear", icon: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5" },
  { id: "boost", icon: "M13 2 3 14h9l-1 8 10-12h-9z" },
];
const action = ref<AllowanceAction | null>(null);
const outcome = ref<AllowanceOutcome | null>(null);

function openAction(next: AllowanceAction) {
  outcome.value = null;
  action.value = next;
}

function actionDone(result: AllowanceOutcome) {
  action.value = null;
  outcome.value = result;
}
```

In the `watch(() => auth.account?.id, ...)` callback, after `selected.value = null;`:

```ts
  action.value = null;
  outcome.value = null;
```

Template, in `.admin-panel-tools` directly after the closing `</PanelHelp>`:

```vue
          <template v-if="canManage">
            <button v-for="item in ALLOWANCE_ACTIONS" :key="item.id" type="button" class="admin-icon" :aria-label="ACTION_LABELS[item.id]" :title="ACTION_LABELS[item.id]" aria-haspopup="dialog" :disabled="!accounts.length" @click="openAction(item.id)">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="item.icon" /></svg>
            </button>
          </template>
```

Inside `<PanelHelp title="Usage">`, after its last `<p>`:

```vue
            <p v-if="canManage">Send free resets, reset usage or boost limits with the buttons here; open a user to remove their resets and boosts.</p>
```

Directly after the closing `</header>`:

```vue
      <ActionMessage v-if="outcome" :kind="outcome.kind" :text="outcome.text" class="admin-panel-text" />
```

In the account `RecordDrawer`, directly after the closing `</div>` of `.drawer-actions`:

```vue
      <AccountAllowances v-if="canManage && selected" :key="selected.account_id" :account-id="selected.account_id" :username="selected.username" @changed="loadDetails" />
```

After that `</RecordDrawer>`:

```vue
    <AllowanceDrawer v-if="canManage" :action="action" :accounts="accounts" :fallback-focus="() => searchField?.focus()" @close="action = null" @done="actionDone" />
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/views/UsageView.test.ts src/radiusScale.test.ts` and `pnpm exec vue-tsc -b`.
  Expected: PASS, no type errors.

---

### Task 7: Real browser, docs and the one commit

**Files:** Modify `apps/stronghold_admin/e2e/fakeApi.ts`, `README.md`, `AGENTS.md`. Create `e2e/allowances.spec.ts`.

- [ ] **Step 1: Extend the fake API.** In `e2e/fakeApi.ts`:

Replace the `USAGE` line with:

```ts
const USAGE = [{ account_id: 1, username: "root", is_active: true, tokens: 1200, turns: 4, last_used_at: null }];

const REPORT = {
  six_hour: { used: 1200, limit: 0, reset_at: null },
  weekly: { used: 1200, limit: 0, reset_at: null },
  report: {
    days: 30, since: "2026-11-01T00:00:00", total_tokens: 1200, input_tokens: 1000, output_tokens: 200, summary_tokens: 0,
    turns: 4, chats: 1, by_agent: [], daily: [], hourly: Array(24).fill(0), group_by: "agent", groups: [],
  },
};

const ALLOWANCES = [{
  account_id: 1, username: "root", auto_use: false,
  resets: [{ id: "r_1", kind: "both", granted_at: "2026-11-20T00:00:00", expires_at: null }],
  boosts: [{ id: "b_1", windows: ["weekly"], percent: 50, granted_at: "2026-11-20T00:00:00", ends_at: "2099-01-01T00:00:00" }],
}];
```

In `USAGE_SETTINGS.usage` add `cached_token_weight: 0.1`. Replace the `FakeState` lines with:

```ts
export interface FakeState { unexpected: string[]; sent: { call: string; body: unknown }[]; }
export const newState = (): FakeState => ({ unexpected: [], sent: [] });
```

In the `GET` block, after the `/api/admin/usage` line:

```ts
      if (pathname === "/api/admin/usage/1") return json(route, REPORT);
      if (pathname === "/api/admin/usage/1/records") return json(route, []);
      if (pathname === "/api/admin/usage-allowances") return json(route, ALLOWANCES);
```

Before `state.unexpected.push(...)`:

```ts
    if (pathname.startsWith("/api/admin/usage-allowances/") && (method === "POST" || method === "DELETE")) {
      state.sent.push({ call: `${method} ${pathname}`, body: request.postDataJSON() });
      return method === "DELETE" ? route.fulfill({ status: 204 }) : json(route, { done: 1, failed: [] });
    }
```

- [ ] **Step 2: Write** `e2e/allowances.spec.ts`

```ts
import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

for (const width of [1280, 375]) {
  test(`a settings manager sends resets, resets everyone and removes a reset at ${width}px`, async ({ page }) => {
    const state = newState();
    await installFakeApi(page, state);
    await page.setViewportSize({ width, height: 700 });
    await page.goto("/usage");
    const fits = () => page.evaluate<boolean>("document.documentElement.scrollWidth <= window.innerWidth");

    await page.getByRole("button", { name: "Send resets", exact: true }).click();
    const send = page.getByRole("dialog", { name: "Send resets", exact: true });
    await send.locator("label.toggle", { hasText: "root" }).click();
    expect(await fits()).toBe(true);
    await send.getByRole("button", { name: "Send resets", exact: true }).click();
    await expect(page.getByText("Resets sent to 1 account.")).toBeVisible();

    await page.getByRole("button", { name: "Reset usage", exact: true }).click();
    const reset = page.getByRole("dialog", { name: "Reset usage", exact: true });
    await reset.getByRole("button", { name: "All users", exact: true }).click();
    await reset.getByRole("button", { name: "Reset usage", exact: true }).click();
    const ask = page.getByRole("dialog", { name: "Reset usage?" });
    await expect(ask).toContainText("all 1 enabled account");
    await ask.getByRole("button", { name: "Reset usage" }).click();
    await expect(page.getByText("Usage reset for 1 account.")).toBeVisible();

    await page.getByRole("button", { name: "View usage for root" }).click();
    await page.getByRole("button", { name: "Remove 6-hour and weekly reset 1" }).click();
    await page.getByRole("dialog", { name: "Remove reset?" }).getByRole("button", { name: "Remove", exact: true }).click();
    await expect(page.getByRole("dialog", { name: "Remove reset?" })).toBeHidden();
    await expect(page.getByRole("dialog", { name: "Usage for root" })).toBeVisible();
    expect(await fits()).toBe(true);

    expect(state.sent.map((entry) => entry.call)).toEqual([
      "POST /api/admin/usage-allowances/resets",
      "POST /api/admin/usage-allowances/clear",
      "DELETE /api/admin/usage-allowances/1/resets/r_1",
    ]);
    expect(state.sent[1]!.body).toEqual({ all: true, windows: ["six_hour"] });
    expect(state.unexpected).toEqual([]);
  });
}
```

- [ ] **Step 3:** Run `pnpm exec playwright test e2e/allowances.spec.ts e2e/pages.spec.ts`. Expected: PASS.
- [ ] **Step 4:** Take one screenshot of the Send resets drawer and one of the account drawer at 1280px and at 375px
  with a temporary script in the scratchpad, look at them, and fix anything cut off, overlapping or unreadable.
- [ ] **Step 5: Docs.** In `apps/stronghold_admin/README.md`, in the "Pages:" paragraph, add
  `` `/api/admin/usage-allowances`, `` after `` `/api/admin/usage`, `` and end the paragraph with:
  `A settings manager can also send free resets, reset usage and boost limits from the Usage page.`
  In `apps/stronghold_admin/AGENTS.md`, replace `Usage, Analytics,` with
  `` Usage (with `settings.manage`: free resets, usage reset and limit boosts), Analytics, ``.
- [ ] **Step 6:** Commit everything once:

```bash
git add apps/stronghold_admin apps/portcullis
git commit -m "feat(stronghold-admin): send resets, reset usage and boost limits"
```

  End the commit message with the attribution line the session gives.

- [ ] **Step 7:** Report what changed, what was run and what was not. Do not publish unless asked.
