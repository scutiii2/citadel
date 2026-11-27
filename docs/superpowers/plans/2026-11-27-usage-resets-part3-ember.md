# Usage resets, Part 3: Ember and installer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task, in one
> session. Steps use checkbox (`- [ ]`) syntax for tracking. No subagent review, no commit per task.

**Goal:** Ember users see their free resets and boosts, use a reset, switch automatic use on, and are told when a reset
was spent; a new Windows installer carries it.

**Architecture:** The existing usage-limits store holds the account's overview and sends the two changes. One component,
`UsageResets`, reads that store and sits in the usage ring's panel and on the Usage page. Pure grouping and texts live in
`features/usage/utils/resets.ts`.

**Tech Stack:** Vue 3 + TypeScript, Pinia, `@citadel/ui`, Vitest, Playwright (installed Chrome, fake API), Tauri.

**Spec:** `docs/superpowers/specs/2026-11-27-usage-resets-and-savings-design.md` (section "Ember").

## Global Constraints

- The same component serves the ring's panel and the Usage page, so phones (no ring) have it too.
- Resets are grouped by kind with the soonest expiry and a **Use** button per kind: confirmed, and off when nothing
  would be cleared.
- **Use automatically** stays pending until the server answers.
- Boost text: "+50% until <date>". When the weight is below 1: "Cached input counts at <percent>".
- The ring stays hidden only when both limits are unlimited and the account has no reset.
- A turn notice with a `message` is shown as it is.
- A server without resets (no `resets` in `/api/usage`) must keep working: the section is simply absent.
- Never call `fetch` directly; radius only through `--radius-*`; no reduced-motion code.
- Out of scope: the other token savings (Part 4).
- Tests: `cd apps/ember && CI=1 pnpm exec vitest run <files>`.

## Files

| File (under `apps/ember/src` unless said) | Responsibility |
|---|---|
| `api/contracts/usage.ts` | window boost, free reset, overview types |
| `features/usage/api/UsageClient.ts` | spend a reset, set the switch |
| `features/usage/stores/usageLimits.ts` | overview and the two changes |
| `features/usage/utils/resets.ts` (new) | grouping and texts |
| `features/usage/components/UsageResets.vue` (new) | the section |
| `features/usage/components/UsageMeter.vue`, `features/usage/UsageView.vue` | where it sits |
| `api/types.ts`, `features/chat/components/TurnNotices.vue` | notice text |
| `features/chat/api/TriageClient.ts`, `features/chat/stores/chat.ts`, `features/chat/views/ChatView.vue` | triage notice, reload |
| `apps/ember/e2e/resets.spec.ts` (new) | the flows in a real browser |

---

### Task 1: Types, client calls and the store

**Files:** Modify `api/contracts/usage.ts`, `features/usage/api/UsageClient.ts`, `features/usage/api/UsageClient.test.ts`,
`features/usage/stores/usageLimits.ts`. Create `features/usage/stores/usageLimits.test.ts`.

**Interfaces — Produces:** `WindowName`, `ResetKind`, `FreeReset`, `UsageOverview`, `UsageWindow.boost?`;
`usageClient.spendReset(id)`, `.setAutoReset(enabled)`; store `usage`, `windows`, `load()`, `spend(id)`,
`setAutoUse(enabled)`.

- [ ] **Step 1: Write the failing tests.**

Add inside `describe("usageClient", ...)` in `features/usage/api/UsageClient.test.ts`:

```ts
  it("spends a reset and sets the automatic switch", async () => {
    await usageClient.spendReset("r_1");
    await usageClient.setAutoReset(true);

    expect(request.mock.calls).toEqual([
      ["POST", "/api/usage/resets/r_1/use"],
      ["PUT", "/api/usage/auto-reset", { enabled: true }],
    ]);
  });
```

`features/usage/stores/usageLimits.test.ts`:

```ts
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, expect, it, vi } from "vitest";
import { usageClient, type MyUsage } from "../api/UsageClient";
import type { UsageOverview } from "../../../api/contracts/usage";
import { useAuthStore } from "../../../stores/auth";
import { useUsageLimitsStore } from "./usageLimits";

vi.mock("../api/UsageClient", () => ({ usageClient: { mine: vi.fn(), spendReset: vi.fn(), setAutoReset: vi.fn() } }));

const overview = (used: number): UsageOverview => ({
  six_hour: { used, limit: 100, reset_at: null }, weekly: { used, limit: 0, reset_at: null }, resets: [], auto_use: false,
});
const report = (used: number): MyUsage => ({ ...overview(used), report: {} as MyUsage["report"] });
const account = (id: number) => ({ id, username: "alice", email: "a@example.com", email_verified: true, roles: [], permissions: [] });
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => (resolve = done));
  return { promise, resolve };
}

beforeEach(() => {
  setActivePinia(createPinia());
  useAuthStore().account = account(1);
  vi.resetAllMocks();
});

it("shows what a change answers with, and drops a read that started before it", async () => {
  const slow = deferred<MyUsage>();
  vi.mocked(usageClient.mine).mockReturnValue(slow.promise);
  vi.mocked(usageClient.spendReset).mockResolvedValue(overview(0));
  const store = useUsageLimitsStore();
  const reading = store.load();

  await store.spend("r_1");
  slow.resolve(report(90));
  await reading;

  expect(usageClient.spendReset).toHaveBeenCalledWith("r_1");
  expect(store.usage?.six_hour.used).toBe(0);
});

it("ignores the answer to a change made for an account that has signed out", async () => {
  const slow = deferred<UsageOverview>();
  vi.mocked(usageClient.setAutoReset).mockReturnValue(slow.promise);
  const store = useUsageLimitsStore();
  const saving = store.setAutoUse(true);

  useAuthStore().account = account(2);
  slow.resolve({ ...overview(5), auto_use: true });
  await saving;

  expect(store.usage).toBeNull();
});

it("passes a refusal to the caller and keeps what is shown", async () => {
  vi.mocked(usageClient.mine).mockResolvedValue(report(40));
  vi.mocked(usageClient.spendReset).mockRejectedValue(new Error("There is nothing to reset yet."));
  const store = useUsageLimitsStore();
  await store.load();

  await expect(store.spend("r_1")).rejects.toThrow("nothing to reset");
  expect(store.usage?.six_hour.used).toBe(40);
});
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/features/usage/api src/features/usage/stores`. Expected: FAIL.
- [ ] **Step 3: Implement.**

Replace `api/contracts/usage.ts`:

```ts
export type WindowName = "six_hour" | "weekly";
export type ResetKind = WindowName | "both";

/** A rolling limit window. limit 0 = unlimited; times are naive UTC. */
export interface UsageWindow {
  /** Tokens as the limit counts them. */
  used: number;
  /** With any boost applied. */
  limit: number;
  reset_at: string | null;
  /** Absent from a server without boosts. */
  boost?: { percent: number; ends_at: string } | null;
}

/** An unused free reset. Times are naive UTC. */
export interface FreeReset {
  id: string;
  kind: ResetKind;
  granted_at: string;
  expires_at: string | null;
}

/** An account's limits, free resets and automatic switch. The reset fields are absent from an older server. */
export interface UsageOverview {
  six_hour: UsageWindow;
  weekly: UsageWindow;
  /** Soonest expiry first. */
  resets?: FreeReset[];
  auto_use?: boolean;
  /** How much of cached input counts toward the limits, 0 to 1. */
  cached_token_weight?: number;
}
```

`features/usage/api/UsageClient.ts`: change the contract import to
`import type { UsageOverview } from "../../../api/contracts/usage";`, replace the `MyUsage` interface with

```ts
export interface MyUsage extends UsageOverview {
  report: UsageReport;
}
```

and add to `usageClient`, after `records`:

```ts
  /** Spends one free reset; answers with the new windows and resets. */
  spendReset: (id: string) => apiRequest<UsageOverview>("POST", `/api/usage/resets/${encodeURIComponent(id)}/use`),
  setAutoReset: (enabled: boolean) => apiRequest<UsageOverview>("PUT", "/api/usage/auto-reset", { enabled }),
```

`features/usage/stores/usageLimits.ts`, replace everything from the doc comment above `useUsageLimitsStore` down to and
including its closing `});` with:

```ts
/** The account's token limits, free resets and automatic switch, as the header's ring and the Usage page show them;
 * the chat view reads them again when an answer ends. A failed read keeps the old numbers; the Usage page is where
 * errors belong. */
export const useUsageLimitsStore = defineStore("usageLimits", () => {
  const auth = useAuthStore();
  const usage = ref<UsageOverview | null>(null);
  let seq = 0; // the newest read: an older answer is dropped
  let epoch = 0; // the signed-in account

  async function load(): Promise<void> {
    const mine = (seq += 1);
    try {
      const result = await usageClient.mine(1);
      if (mine === seq) usage.value = result;
    } catch {
      // keep what is shown
    }
  }

  /** Sends a change and shows what the server answers with. A refusal is thrown to the caller. */
  async function change(request: () => Promise<UsageOverview>): Promise<void> {
    const mine = epoch;
    const result = await request();
    if (mine !== epoch) return;
    seq += 1; // a read still on its way may hold the numbers from before the change
    usage.value = result;
  }

  const spend = (id: string) => change(() => usageClient.spendReset(id));
  const setAutoUse = (enabled: boolean) => change(() => usageClient.setAutoReset(enabled));

  // Another account must never see these, nor a late answer for the one before.
  watch(() => auth.account?.id, () => {
    seq += 1;
    epoch += 1;
    usage.value = null;
  }, { flush: "sync" });

  /** Only the windows that have a limit. */
  const windows = computed(() => {
    const u = usage.value;
    if (!u) return [];
    return [
      { key: "6 h", title: "Last 6 hours", window: u.six_hour },
      { key: "Week", title: "Last 7 days", window: u.weekly },
    ]
      .filter((entry) => entry.window.limit > 0)
      .map((entry) => ({ ...entry, percent: usagePercent(entry.window) }));
  });

  return { usage, windows, load, spend, setAutoUse };
});
```

In that file change the imports: `import { usageClient } from "../api/UsageClient";` and add
`import type { UsageOverview } from "../../../api/contracts/usage";`.

- [ ] **Step 4:** Run `pnpm exec vitest run src/features/usage/api src/features/usage/stores`. Expected: PASS.

---

### Task 2: Grouping and texts

**Files:** Create `features/usage/utils/resets.ts`, `features/usage/utils/resets.test.ts`.

**Interfaces — Consumes:** Task 1. **Produces:** `ResetGroup { kind, title, count, next, clears }`,
`resetGroups(resets, overview)`, `confirmText(kind)`, `boostLines(overview)`, `cachedText(weight)`.

- [ ] **Step 1: Write the failing tests** (`features/usage/utils/resets.test.ts`)

```ts
import { expect, it } from "vitest";
import type { FreeReset, UsageOverview } from "../../../api/contracts/usage";
import { boostLines, cachedText, confirmText, resetGroups } from "./resets";

const reset = (id: string, kind: FreeReset["kind"], expires_at: string | null = null): FreeReset =>
  ({ id, kind, granted_at: "2026-11-01T00:00:00", expires_at });
const overview = (six: number, week: number): UsageOverview => ({
  six_hour: { used: six, limit: 100, reset_at: null }, weekly: { used: week, limit: 100, reset_at: null },
});

it("groups by kind and offers the first of each, which expires soonest", () => {
  const groups = resetGroups(
    [reset("r_soon", "six_hour", "2026-12-01T00:00:00"), reset("r_both", "both"), reset("r_later", "six_hour")],
    overview(10, 0),
  );

  expect(groups.map((g) => [g.kind, g.count, g.next.id])).toEqual([["six_hour", 2, "r_soon"], ["both", 1, "r_both"]]);
});

it("marks a reset that would clear nothing", () => {
  const groups = resetGroups([reset("a", "six_hour"), reset("b", "weekly"), reset("c", "both")], overview(0, 5));

  expect(groups.map((g) => g.clears)).toEqual([false, true, true]);
});

it("says what using one does", () => {
  expect(confirmText("six_hour")).toBe("Your 6-hour usage goes back to zero. The reset is used up.");
  expect(confirmText("both")).toBe("Your 6-hour and weekly usage go back to zero. The reset is used up.");
});

it("lists the active boosts", () => {
  const usage = overview(0, 0);
  usage.weekly.boost = { percent: 50, ends_at: "2099-06-15T00:00:00" }; // mid-year: the same year in every time zone

  const lines = boostLines(usage);

  expect(lines).toHaveLength(1);
  expect(lines[0]).toMatch(/^Weekly limit: \+50% until .+2099/);
});

it("mentions cached input only when it counts for less", () => {
  expect(cachedText(0.1)).toBe("Cached input counts at 10%.");
  expect(cachedText(1)).toBe("");
  expect(cachedText(undefined)).toBe("");
});
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/features/usage/utils/resets.test.ts`. Expected: FAIL, module missing.
- [ ] **Step 3: Implement** `features/usage/utils/resets.ts`

```ts
/** How free resets and boosts are grouped and worded. */
import type { FreeReset, ResetKind, UsageOverview, WindowName } from "../../../api/contracts/usage";
import { formatUtc } from "../../../utils/time";

const KINDS: ResetKind[] = ["six_hour", "weekly", "both"];
const TITLES: Record<ResetKind, string> = {
  six_hour: "6-hour reset", weekly: "Weekly reset", both: "6-hour and weekly reset",
};
const COVERS: Record<ResetKind, WindowName[]> = { six_hour: ["six_hour"], weekly: ["weekly"], both: ["six_hour", "weekly"] };
const EFFECT: Record<ResetKind, string> = {
  six_hour: "6-hour usage goes", weekly: "weekly usage goes", both: "6-hour and weekly usage go",
};
const LIMITS: Record<WindowName, string> = { six_hour: "6-hour limit", weekly: "Weekly limit" };

export interface ResetGroup {
  kind: ResetKind;
  title: string;
  count: number;
  /** The one to spend. */
  next: FreeReset;
  /** Whether any window it covers has tokens to clear. */
  clears: boolean;
}

/** One entry per kind the account holds. `resets` come soonest expiry first, so each group's first is the one to spend. */
export function resetGroups(resets: FreeReset[], usage: UsageOverview): ResetGroup[] {
  return KINDS.flatMap((kind) => {
    const own = resets.filter((reset) => reset.kind === kind);
    const next = own[0];
    if (!next) return [];
    return [{ kind, title: TITLES[kind], count: own.length, next, clears: COVERS[kind].some((name) => usage[name].used > 0) }];
  });
}

export const confirmText = (kind: ResetKind): string => `Your ${EFFECT[kind]} back to zero. The reset is used up.`;

export function boostLines(usage: UsageOverview): string[] {
  return (["six_hour", "weekly"] as const).flatMap((name) => {
    const boost = usage[name].boost;
    return boost ? [`${LIMITS[name]}: +${boost.percent}% until ${formatUtc(boost.ends_at)}`] : [];
  });
}

/** "" when cached input counts in full, or the server says nothing about it. */
export function cachedText(weight: number | undefined): string {
  return weight === undefined || weight >= 1 ? "" : `Cached input counts at ${Math.round(weight * 100)}%.`;
}
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/features/usage/utils/resets.test.ts`. Expected: PASS.

---

### Task 3: The resets section

**Files:** Create `features/usage/components/UsageResets.vue`, `features/usage/components/UsageResets.test.ts`.

**Interfaces — Consumes:** Tasks 1 and 2. **Produces:** `<UsageResets>` emitting `changed` after a reset is used. It
reads the store and never loads it.

- [ ] **Step 1: Write the failing tests** (`features/usage/components/UsageResets.test.ts`)

```ts
import { ConfirmModal } from "@citadel/ui";
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import { usageClient, type MyUsage } from "../api/UsageClient";
import type { UsageOverview } from "../../../api/contracts/usage";
import { ApiError } from "../../../api/http";
import { useAuthStore } from "../../../stores/auth";
import { useUsageLimitsStore } from "../stores/usageLimits";
import UsageResets from "./UsageResets.vue";

vi.mock("../api/UsageClient", () => ({ usageClient: { mine: vi.fn(), spendReset: vi.fn(), setAutoReset: vi.fn() } }));

const overview = (extra: Partial<UsageOverview> = {}): UsageOverview => ({
  six_hour: { used: 50, limit: 100, reset_at: null },
  weekly: { used: 0, limit: 150, reset_at: null, boost: { percent: 50, ends_at: "2099-01-01T00:00:00" } },
  resets: [
    { id: "r_1", kind: "six_hour", granted_at: "2026-11-01T00:00:00", expires_at: "2099-02-01T00:00:00" },
    { id: "r_2", kind: "six_hour", granted_at: "2026-11-02T00:00:00", expires_at: null },
    { id: "r_3", kind: "weekly", granted_at: "2026-11-02T00:00:00", expires_at: null },
  ],
  auto_use: false,
  cached_token_weight: 0.1,
  ...extra,
});

beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close ??= function () { this.removeAttribute("open"); };
});
let wrapper: Awaited<ReturnType<typeof show>>;
beforeEach(() => {
  vi.resetAllMocks();
  setActivePinia(createPinia());
  useAuthStore().account = { id: 1, username: "alice", email: "a@example.com", email_verified: true, roles: [], permissions: [] };
});
afterEach(() => wrapper?.unmount());

async function show(usage: UsageOverview = overview()) {
  vi.mocked(usageClient.mine).mockResolvedValue({ ...usage, report: {} as MyUsage["report"] });
  await useUsageLimitsStore().load();
  const mounted = mount(UsageResets, { attachTo: document.body });
  await flushPromises();
  return mounted;
}
const asking = () => wrapper.findAllComponents(ConfirmModal).find((modal) => modal.props("open"));
const button = (kind: string) => wrapper.get<HTMLButtonElement>(`[data-test="use-${kind}"]`);
const auto = () => wrapper.get<HTMLInputElement>('[data-test="auto-reset"]');

it("lists resets by kind, the boost and the cached share", async () => {
  wrapper = await show();

  expect(wrapper.text()).toContain("6-hour reset ×2");
  expect(wrapper.text()).toContain("Next expires");
  expect(wrapper.text()).toContain("Weekly limit: +50% until");
  expect(wrapper.text()).toContain("Cached input counts at 10%.");
});

it("turns Use off when nothing would be cleared", async () => {
  wrapper = await show();

  expect(button("six_hour").element.disabled).toBe(false);
  expect(button("weekly").element.disabled).toBe(true);
  expect(wrapper.text()).toContain("Nothing to clear yet.");
});

it("asks, then spends the soonest reset and reports the change", async () => {
  vi.mocked(usageClient.spendReset).mockResolvedValue(overview({ resets: [] }));
  wrapper = await show();

  await button("six_hour").trigger("click");
  expect(usageClient.spendReset).not.toHaveBeenCalled();
  asking()!.vm.$emit("confirm");
  await flushPromises();

  expect(usageClient.spendReset).toHaveBeenCalledWith("r_1");
  expect(wrapper.text()).toContain("You have no free resets.");
  expect(wrapper.emitted("changed")).toHaveLength(1);
});

it("says why a reset was refused and reads the numbers again", async () => {
  vi.mocked(usageClient.spendReset).mockRejectedValue(new ApiError(404, "That reset is not available."));
  wrapper = await show();

  await button("six_hour").trigger("click");
  asking()!.vm.$emit("confirm");
  await flushPromises();

  expect(wrapper.get('[role="alert"]').text()).toContain("not available");
  expect(usageClient.mine).toHaveBeenCalledTimes(2);
  expect(wrapper.emitted("changed")).toBeUndefined();
});

it("keeps the switch on its saved value until the server answers", async () => {
  let answer!: (value: UsageOverview) => void;
  vi.mocked(usageClient.setAutoReset).mockReturnValue(new Promise((resolve) => (answer = resolve)));
  wrapper = await show();

  await auto().setValue(true);
  expect(usageClient.setAutoReset).toHaveBeenCalledWith(true);
  expect(auto().element.checked).toBe(false);
  expect(auto().element.disabled).toBe(true);

  answer(overview({ auto_use: true }));
  await flushPromises();
  expect(auto().element.checked).toBe(true);
  expect(auto().element.disabled).toBe(false);
});

it("leaves the switch off when saving fails", async () => {
  vi.mocked(usageClient.setAutoReset).mockRejectedValue(new Error("Stronghold is unavailable"));
  wrapper = await show();

  await auto().setValue(true);
  await flushPromises();

  expect(auto().element.checked).toBe(false);
  expect(wrapper.get('[role="alert"]').text()).toContain("unavailable");
});

it("shows nothing for a server without resets", async () => {
  wrapper = await show({ six_hour: { used: 1, limit: 10, reset_at: null }, weekly: { used: 1, limit: 10, reset_at: null } });

  expect(wrapper.find("section").exists()).toBe(false);
});
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/features/usage/components/UsageResets.test.ts`. Expected: FAIL, missing.
- [ ] **Step 3: Implement** `features/usage/components/UsageResets.vue`

```vue
<script setup lang="ts">
// The account's free resets, the automatic-use switch and active boosts, in the usage ring's panel and on the Usage
// page. Nothing shows with a server that has no resets.
import { computed, ref, watch } from "vue";
import { ConfirmModal, ToggleSwitch } from "@citadel/ui";
import { useUsageLimitsStore } from "../stores/usageLimits";
import { boostLines, cachedText, confirmText, resetGroups, type ResetGroup } from "../utils/resets";
import { errorMessage } from "../../../utils/errors";
import { formatUtc } from "../../../utils/time";

/** `changed`: a reset was used, so numbers shown elsewhere are out of date. */
const emit = defineEmits<{ changed: [] }>();

const store = useUsageLimitsStore();
const overview = computed(() => (store.usage?.resets ? store.usage : null));
const groups = computed(() => (overview.value ? resetGroups(overview.value.resets ?? [], overview.value) : []));
const boosts = computed(() => (overview.value ? boostLines(overview.value) : []));
const cached = computed(() => cachedText(overview.value?.cached_token_weight));

const asking = ref<ResetGroup | null>(null);
const spending = ref(false);
const switching = ref(false);
const error = ref("");

async function spend(): Promise<void> {
  const chosen = asking.value;
  if (!chosen || spending.value) return;
  spending.value = true;
  error.value = "";
  try {
    await store.spend(chosen.next.id);
    emit("changed");
  } catch (err) {
    error.value = errorMessage(err);
    void store.load(); // it may be used or expired already
  }
  spending.value = false;
  asking.value = null;
}

function dismiss(): void {
  if (!spending.value) asking.value = null;
}

async function toggleAuto(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const wanted = input.checked;
  input.checked = !wanted; // the saved value stays until the server answers
  if (switching.value) return;
  switching.value = true;
  error.value = "";
  try {
    await store.setAutoUse(wanted);
  } catch (err) {
    error.value = errorMessage(err);
  }
  switching.value = false;
}

watch(() => overview.value === null, (gone) => {
  if (!gone) return;
  asking.value = null;
  error.value = "";
});
</script>

<template>
  <section v-if="overview" class="resets" aria-label="Free resets">
    <h3>Free resets</h3>
    <p v-if="!groups.length" class="note">You have no free resets.</p>
    <ul v-else>
      <li v-for="group in groups" :key="group.kind">
        <span class="what">
          <strong>{{ group.title }}<template v-if="group.count > 1"> ×{{ group.count }}</template></strong>
          <span class="note">{{ group.next.expires_at ? `${group.count > 1 ? "Next expires" : "Expires"} ${formatUtc(group.next.expires_at)}` : "No expiry" }}</span>
          <span v-if="!group.clears" class="note">Nothing to clear yet.</span>
        </span>
        <button type="button" class="pill-btn ghost" :data-test="`use-${group.kind}`" :aria-label="`Use ${group.title.toLowerCase()}`" :disabled="!group.clears || spending" @click="asking = group">Use</button>
      </li>
    </ul>
    <div class="auto">
      <ToggleSwitch small data-test="auto-reset" :checked="overview.auto_use === true" :disabled="switching" :aria-busy="switching" @change="toggleAuto">Use automatically</ToggleSwitch>
      <p class="note" role="status">{{ switching ? "Saving…" : "Spends a free reset when a question would be blocked." }}</p>
    </div>
    <p v-for="line in boosts" :key="line" class="boost">{{ line }}</p>
    <p v-if="cached" class="note">{{ cached }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <ConfirmModal
      :open="asking !== null"
      :title="asking ? `Use ${asking.title.toLowerCase()}?` : ''"
      :message="asking ? confirmText(asking.kind) : ''"
      confirm-label="Use reset"
      :busy="spending"
      @confirm="spend"
      @close="dismiss"
    />
  </section>
</template>

<style scoped>
.resets {
  display: grid;
  gap: 8px;
  min-width: 0;
}
h3 {
  margin: 0;
  font-size: 1em;
}
ul {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.what {
  display: grid;
  gap: 2px;
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 0.85rem;
}
li > button {
  flex: none;
}
.auto {
  display: grid;
  justify-items: start;
  gap: 2px;
}
.note,
.boost,
.error {
  margin: 0;
  font-size: 0.75rem;
}
.note {
  color: var(--muted);
}
.error {
  color: var(--danger);
}
@media (max-width: 767px) {
  li > button {
    min-height: 44px;
    min-width: 64px;
  }
}
</style>
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/features/usage/components/UsageResets.test.ts`. Expected: PASS.

---

### Task 4: The ring's panel and the Usage page

**Files:** Modify `features/usage/components/UsageMeter.vue`, `UsageMeter.test.ts`, `features/usage/UsageView.vue`,
`features/usage/UsageView.test.ts`.

**Interfaces — Consumes:** Task 3.

- [ ] **Step 1: Add the failing tests.**

In `UsageMeter.test.ts`, inside `describe("UsageMeter", ...)`:

```ts
  const withReset = (limit: number): MyUsage => ({
    ...usage(window(5, limit), window(5, limit)),
    resets: [{ id: "r_1", kind: "both", granted_at: "2026-11-01T00:00:00", expires_at: null }],
    auto_use: false,
  });

  it("shows with a free reset even when no limit is set", async () => {
    mine.mockResolvedValue(withReset(0));
    const { wrapper } = await setup();

    expect(button(wrapper).attributes("aria-label")).toBe("Usage limits: none set, free resets available");
    await button(wrapper).trigger("click");
    await flushPromises();

    expect(wrapper.get(".panel").text()).toContain("No limit is set.");
    expect(wrapper.get(".panel").text()).toContain("6-hour and weekly reset");
  });

  it("leaves Escape to a dialog inside the panel", async () => {
    mine.mockResolvedValue(withReset(100));
    const { wrapper } = await setup();
    await button(wrapper).trigger("click");
    await flushPromises();

    await wrapper.get("dialog").trigger("keydown", { key: "Escape" });

    expect(wrapper.find(".panel").exists()).toBe(true);
  });
```

In `UsageView.test.ts`, at the end:

```ts
it("shows the account's free resets under the limits", async () => {
  mine.mockResolvedValue({ ...usage(), resets: [{ id: "r_1", kind: "weekly", granted_at: "2026-10-01T00:00:00", expires_at: null }], auto_use: false });

  const wrapper = await mountView();

  expect(wrapper.get(".resets").classes()).toContain("panel");
  expect(wrapper.get(".resets").text()).toContain("Weekly reset");
});
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/features/usage`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**

`UsageMeter.vue` script: add `import UsageResets from "./UsageResets.vue";`. Replace the `label` computed with:

```ts
const hasResets = computed(() => (store.usage?.resets?.length ?? 0) > 0);
const label = computed(() => {
  if (!store.windows.length) return "Usage limits: none set, free resets available";
  const parts = store.windows.map((w) => `${w.title.toLowerCase()} ${w.percent}%`);
  return `Usage limits: ${parts.join(", ")}${almost.value ? ", almost used up" : ""}`;
});
```

and add after `function close(...)`:

```ts
/** Escape closes the panel, except from a question inside it, which answers the key itself. */
function onEscape(event: KeyboardEvent): void {
  if ((event.target as Element).closest("dialog")) return;
  event.preventDefault();
  event.stopPropagation();
  close(true);
}
```

Template: replace the root's opening tag with

```vue
  <div v-if="store.windows.length || hasResets" ref="root" class="usage-meter" @keydown.esc="onEscape">
```

and replace `<p class="note">An administrator sets these limits.</p>` with

```vue
      <p class="note">{{ store.windows.length ? "An administrator sets these limits." : "No limit is set." }}</p>
      <UsageResets />
```

Style: in `.panel` change `width: 260px;` to `width: 280px;` and add `max-height: calc(100dvh - 72px);` and
`overflow-y: auto;`. After the `h2` rule add:

```css
.panel :deep(.resets) {
  padding-top: 10px;
  border-top: 1px solid var(--border);
}
.panel :deep(.resets h3) {
  font-size: 0.85rem;
}
```

`UsageView.vue` script: add

```ts
import UsageResets from "./components/UsageResets.vue";
import { useUsageLimitsStore } from "./stores/usageLimits";
```

after `const auth = useAuthStore();` add `const limits = useUsageLimitsStore();`, and replace the `onMounted` block with:

```ts
onMounted(() => {
  void load();
  void loadYear();
  if (auth.hasPermission("chat.use")) void limits.load(); // the resets section reads these
});
```

Template: directly before `<div class="stats">` add:

```vue
        <UsageResets class="panel" @changed="load" />
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/features/usage`. Expected: PASS.

---

### Task 5: Telling the user a reset was spent

**Files:** Modify `api/types.ts`, `features/chat/components/TurnNotices.vue`, `TurnNotices.test.ts`,
`features/chat/api/TriageClient.ts`, `features/chat/stores/chat.ts`, `chat.test.ts`,
`features/chat/views/ChatView.vue`.

- [ ] **Step 1: Add the failing tests.**

In `TurnNotices.test.ts`, inside the `describe`:

```ts
  it("shows a notice with its own text as it is", () => {
    const message = "A free weekly reset was used so this question could run.";
    const w = mount(TurnNotices, { props: { notices: [{ id: "usage-reset", label: "", error: "", message }] } });

    expect(w.get("li").text()).toBe(message);
  });
```

In `chat.test.ts`, inside `describe("askTriage (a typed question to the Triage Assistant)", ...)`:

```ts
  it("shows what was spent so the question could run", async () => {
    const chat = await openChat(FOUR);
    const notice = "A free 6-hour reset was used so this question could run.";
    vi.mocked(triageClient.ask).mockResolvedValue({ kind: "yes_no", answer: "no", yes: 0.1, confidence: 0.9, uncertain: false, notice });
    client.append.mockResolvedValue(undefined as never);

    await chat.askTriage(FORM);
    await flushPromises();

    expect(chat.notices.map((n) => n.message)).toEqual([notice]);
  });
```

- [ ] **Step 2:** Run `pnpm exec vitest run src/features/chat/components/TurnNotices.test.ts src/features/chat/stores/chat.test.ts`.
  Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**

`api/types.ts`, replace the `TurnNotice` block:

```ts
/** Something to tell the user about a turn: a private extension it could not use and why, or a ready sentence. */
export interface TurnNotice {
  id: string;
  label: string;
  error: string;
  /** Shown as it is, instead of the extension sentence. */
  message?: string;
}
```

`TurnNotices.vue`, replace the `<li>` block:

```vue
      <li v-for="n in notices" :key="n.id">
        <template v-if="n.message">{{ n.message }}</template>
        <template v-else><strong>{{ n.label }}</strong> wasn't used in this answer: {{ n.error }}</template>
      </li>
```

`TriageClient.ts`, in `interface Common` add:

```ts
  /** Set when a free usage reset was spent so the question could run. */
  notice?: string;
```

`chat.ts`, in `askTriage`: replace

```ts
    sendError.value = "";
    working.value = "Asking the Triage Assistant ...";
```

with

```ts
    sendError.value = "";
    notices.value = [];
    working.value = "Asking the Triage Assistant ...";
```

and directly after `conversation.messages.push(answered);` add:

```ts
        if (answer.notice && started === generation) {
          notices.value = [{ id: "usage-reset", label: "", error: "", message: answer.notice }];
        }
```

`ChatView.vue`, replace

```ts
watch(busy, (running) => {
  if (!running) void usageLimits.load();
});
```

with

```ts
// A Triage Assistant question uses tokens too, and may have spent a free reset.
watch(() => busy.value || !!working.value, (running) => {
  if (!running) void usageLimits.load();
});
```

- [ ] **Step 4:** Run `pnpm exec vitest run src/features/chat/components/TurnNotices.test.ts src/features/chat/stores/chat.test.ts src/architecture.test.ts`
  and `pnpm exec vue-tsc -b`. Expected: PASS, no type errors.

---

### Task 6: Real browser and commit

**Files:** Create `apps/ember/e2e/resets.spec.ts`.

- [ ] **Step 1: Write** `e2e/resets.spec.ts`

```ts
import { expect, test, type Page } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

const report = {
  total_cost: null, currency: "USD", unpriced_tokens: 0, days: 30, since: "2026-11-01", total_tokens: 0,
  input_tokens: 0, output_tokens: 0, summary_tokens: 0, turns: 0, chats: 0, by_agent: [], daily: [],
  hourly: Array(24).fill(0), group_by: "agent", groups: [],
};

/** A fake account with one 6-hour reset and a weekly boost; the two changes alter what it answers. */
async function account(page: Page) {
  await installFakeApi(page, newState());
  let used = 900_000;
  let auto = false;
  let resets = [{ id: "r_1", kind: "six_hour", granted_at: "2026-11-01T00:00:00", expires_at: "2099-02-01T00:00:00" }];
  const overview = () => ({
    six_hour: { used, limit: 1_000_000, reset_at: used ? "2026-11-27T20:00:00" : null, boost: null },
    weekly: { used: 3_100_000, limit: 7_500_000, reset_at: "2026-12-01T08:00:00", boost: { percent: 50, ends_at: "2099-01-01T00:00:00" } },
    resets, auto_use: auto, cached_token_weight: 0.1,
  });
  // Registered after the fake API, so these answer first.
  await page.route("**/api/usage?**", (route) => route.fulfill({ json: { ...overview(), report } }));
  await page.route("**/api/usage/resets/r_1/use", (route) => {
    used = 0;
    resets = [];
    return route.fulfill({ json: overview() });
  });
  await page.route("**/api/usage/auto-reset", (route) => {
    auto = (route.request().postDataJSON() as { enabled: boolean }).enabled;
    return route.fulfill({ json: overview() });
  });
}

test("a reset is used from the usage ring and the switch is saved", async ({ page }) => {
  await account(page);
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/chat");
  await page.locator(".app-header button.meter").click();
  const panel = page.locator(".usage-meter .panel");
  await expect(panel).toContainText("Weekly limit: +50% until");
  await expect(panel).toContainText("Cached input counts at 10%.");
  if (process.env.PROBE_RING) await page.screenshot({ path: process.env.PROBE_RING });

  await panel.getByRole("button", { name: "Use 6-hour reset" }).click();
  const ask = page.getByRole("dialog", { name: "Use 6-hour reset?" });
  await page.keyboard.press("Escape");
  await expect(ask).toBeHidden();
  await expect(panel).toBeVisible();

  await panel.getByRole("button", { name: "Use 6-hour reset" }).click();
  await ask.getByRole("button", { name: "Use reset" }).click();
  await expect(panel).toContainText("0 of 1,000,000 tokens");
  await expect(panel).toContainText("You have no free resets.");

  await panel.getByText("Use automatically").click();
  await expect(panel.getByRole("switch")).toBeChecked();
});

test("a phone has the resets on the Usage page", async ({ page }) => {
  await account(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto("/usage");
  const section = page.getByRole("region", { name: "Free resets" });
  await section.getByRole("button", { name: "Use 6-hour reset" }).scrollIntoViewIfNeeded();
  expect(await page.evaluate<boolean>("document.documentElement.scrollWidth <= window.innerWidth")).toBe(true);
  if (process.env.PROBE_PHONE) await page.screenshot({ path: process.env.PROBE_PHONE });

  await section.getByRole("button", { name: "Use 6-hour reset" }).click();
  await page.getByRole("dialog", { name: "Use 6-hour reset?" }).getByRole("button", { name: "Use reset" }).click();
  await expect(section).toContainText("You have no free resets.");
});
```

- [ ] **Step 2:** Run `pnpm exec playwright test e2e/resets.spec.ts e2e/usage.spec.ts` with `PROBE_RING` and
  `PROBE_PHONE` set to files in the scratchpad. Expected: PASS. Look at both screenshots and fix anything cut off,
  overlapping or unreadable.
- [ ] **Step 3:** Commit everything once:

```bash
git add apps/ember
git commit -m "feat(ember): free usage resets, boosts and reset notices"
```

  End the commit message with the attribution line the session gives.

---

### Task 7: The installer

- [ ] **Step 1:** In `apps/ember` run `pnpm run release` in the background (it takes several minutes). Expected: exit 0
  and a new `releases/Ember_0.1.0_x64-setup.exe` in the Citadel root.
- [ ] **Step 2:** `cp apps/ember/src-tauri/target/release/ember.exe releases/Ember.exe` (from the Citadel root). Check
  both files carry today's time.
- [ ] **Step 3:** Report what changed, what was run and what was not. Ask before publishing live
  (`python tools/publish_live.py`); publishing covers Parts 1 to 3.
