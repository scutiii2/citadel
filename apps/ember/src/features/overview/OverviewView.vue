<script setup lang="ts">
import { PageLayout } from "@citadel/ui";
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";
import { commandsClient } from "../../api/tools/CommandsClient";
import EmberLogo from "../../components/layout/EmberLogo.vue";
import { visiblePages } from "../../router/pages";
import { useAuthStore } from "../../stores/auth";
import { usePageVisibilityStore } from "../../stores/navigation/pageVisibility";
import { ADMIN_ACCESS_PERMISSIONS, emberAdminUrl } from "../../utils/navigation/adminLink";
import { agentsClient } from "../agents/api/AgentsClient";
import { useChatStore } from "../chat/stores/chat";
import { chatPath } from "../chat/composables/useChatRoute";
import { greetingFor, STARTERS, whenLabel } from "../chat/utils/welcome";
import { ticketsClient } from "../tickets/api/TicketsClient";
import { usageClient } from "../usage/api/UsageClient";
import { resetText, useUsageLimitsStore } from "../usage/stores/usageLimits";

// Account is always available and is not part of the permission-gated rail.
const ACCOUNT_ICON = ["M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2", "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0z"];
const ADMIN_ICON = ["M12 3 3 7v5c0 5 5 8 9 10 4-2 9-5 9-10V7z"];
const RECENT = 5;

const auth = useAuthStore();
const pageVisibility = usePageVisibilityStore();
const chat = useChatStore();
const limits = useUsageLimitsStore();
const router = useRouter();
const now = new Date();

const can = (permission: string | string[]) => [permission].flat().some((p) => auth.hasPermission(p));
const adminUrl = emberAdminUrl();
const canAdmin = computed(() => ADMIN_ACCESS_PERMISSIONS.some(auth.hasPermission));
const pages = computed(() => visiblePages((p) => auth.hasPermission(p), pageVisibility.hidden));
const canChat = computed(() => pages.value.some((p) => p.to === "/"));
const tiles = computed(() => [
  ...pages.value.filter((p) => p.to !== "/"),
  { to: "/account", label: "Account", description: "Your email, password, and signed-in devices.", icon: ACCOUNT_ICON },
]);
const recent = computed(() => chat.sortedConversations.slice(0, RECENT));

/** Live counts from the clients each page already uses. A count that fails shows Unavailable, never zero. */
type Count = number | null | "failed";
const unread = ref<Count>(null);
const agents = ref<Count>(null);
const capabilities = ref<Count>(null);
const tokens = ref<Count>(null);
const stats = computed(() => [
  { to: "/tickets", label: "Unread ticket replies", count: unread.value, shown: can("tickets.create") },
  { to: "/agents", label: "Agents running", count: agents.value, shown: can("chat.use") },
  { to: "/capabilities", label: "Capabilities on", count: capabilities.value, shown: can(["tools.view", "chat.use"]) },
  { to: "/usage", label: "Tokens, last 7 days", count: tokens.value, shown: can("chat.use") },
].filter((stat) => stat.shown));
const countText = (count: Count) => (typeof count === "number" ? count.toLocaleString("en-US") : count === "failed" ? "Unavailable" : "…");
const subtitle = computed(() => {
  const replies = typeof unread.value === "number" ? unread.value : 0;
  if (replies > 0) return `${replies} ticket ${replies === 1 ? "reply is" : "replies are"} waiting for you.`;
  return now.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
});

async function load(target: { value: Count }, fetch: () => Promise<number>): Promise<void> {
  try { target.value = await fetch(); } catch { target.value = "failed"; }
}
onMounted(() => {
  if (!auth.account || auth.needsVerification) return;
  if (can("tickets.create")) void load(unread, () => ticketsClient.unreadCount());
  if (can("chat.use")) {
    void load(agents, async () => (await agentsClient.list()).filter((a) => a.status === "running").length);
    void load(tokens, async () => (await usageClient.mine(7)).report.total_tokens);
    void limits.load();
  }
  if (can(["tools.view", "chat.use"])) void load(capabilities, async () => (await commandsClient.capabilities()).filter((c) => c.enabled).length);
});

const question = ref("");
const askError = ref("");
const asking = ref(false);
const askBox = ref<HTMLInputElement | null>(null);

/** A starter only fills the box, as on the new chat screen. */
function starter(prompt: string): void {
  question.value = prompt;
  askBox.value?.focus();
}

/** The chat list must be in first: a list arriving later would drop the new chat. */
function listReady(): Promise<void> {
  if (chat.listReady) return Promise.resolve();
  return new Promise((resolve) => {
    const stop = watch(() => chat.listReady, (ready) => {
      if (!ready) return;
      stop();
      resolve();
    });
  });
}

/** Sends the question in a new chat, the ask box travelling into the chat's message box. */
async function ask(): Promise<void> {
  const text = question.value.trim();
  if (!text || asking.value) return;
  asking.value = true;
  askError.value = "";
  await listReady();
  chat.newChat();
  if (chat.busy || chat.working) {
    askError.value = "Ember is still working on something. Try again in a moment.";
    asking.value = false;
    return;
  }
  const root = document.documentElement;
  const open = async (): Promise<void> => {
    await router.push(chatPath(null));
    await nextTick();
    // A refused question (limit reached, agent gone) goes back into the chat page's box, beside the error.
    void chat.send(text).then((sent) => { if (!sent) chat.returned = text; });
    await nextTick();
  };
  if (!document.startViewTransition) return open();
  root.classList.add("ask-go");
  await document.startViewTransition(open).finished.finally(() => root.classList.remove("ask-go"));
}
</script>

<template>
  <PageLayout title="Overview" class="overview">
    <div class="board">
      <div class="hello">
        <EmberLogo class="flame" />
        <div>
          <h3>{{ greetingFor(now, auth.account?.username) }}</h3>
          <p>{{ subtitle }}</p>
        </div>
      </div>

      <section v-if="canChat" aria-label="Start a chat">
        <form class="ask" @submit.prevent="ask">
          <input ref="askBox" v-model="question" aria-label="Ask Ember" placeholder="Ask Ember anything…" autocomplete="off" />
          <button type="submit" class="send" aria-label="Start chat" :disabled="!question.trim() || asking">
            <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6" /></svg>
          </button>
        </form>
        <p v-if="askError" class="ask-error" role="alert">{{ askError }}</p>
        <div class="chips">
          <button v-for="s in STARTERS" :key="s.title" type="button" @click="starter(s.prompt)">{{ s.title }}</button>
        </div>
      </section>

      <div v-if="canChat" class="two">
        <section aria-labelledby="recent-heading">
          <h4 id="recent-heading">Continue <RouterLink to="/">All chats</RouterLink></h4>
          <div class="card">
            <RouterLink v-for="c in recent" :key="c.id" :to="chatPath(c.id)" class="row">
              <b>{{ c.title }}</b><small>{{ whenLabel(c.updatedAt, now) }}</small>
            </RouterLink>
            <p v-if="recent.length === 0" class="none">{{ chat.listReady ? "No chats yet. Ask something above." : "Loading chats…" }}</p>
          </div>
        </section>
        <section aria-labelledby="limits-heading">
          <h4 id="limits-heading">Usage <RouterLink to="/usage">Details</RouterLink></h4>
          <div class="card limits">
            <div v-for="w in limits.windows" :key="w.key">
              <p><span>{{ w.title }}</span><small>{{ w.percent }}%<template v-if="resetText(w)"> · {{ resetText(w) }}</template></small></p>
              <div class="bar" role="progressbar" :aria-label="w.title" :aria-valuenow="w.percent" aria-valuemin="0" aria-valuemax="100">
                <i :style="{ width: `${w.percent}%` }" />
              </div>
            </div>
            <p v-if="limits.windows.length === 0" class="none">No limit is set.</p>
          </div>
        </section>
      </div>

      <section v-if="stats.length" aria-labelledby="now-heading">
        <h4 id="now-heading">Right now</h4>
        <div class="card stats">
          <RouterLink v-for="stat in stats" :key="stat.to" :to="stat.to" class="tile" :class="{ warn: stat.to === '/tickets' && Number(stat.count) > 0 }">
            <strong>{{ countText(stat.count) }}</strong><small>{{ stat.label }}</small>
          </RouterLink>
        </div>
      </section>

      <p v-if="pages.length === 0" class="none">Your role gives you no pages yet - ask an administrator.</p>
      <section aria-labelledby="jump-heading">
        <h4 id="jump-heading">Jump to</h4>
        <nav class="jump" aria-label="Pages">
          <RouterLink v-for="p in tiles" :key="p.to" :to="p.to" class="jump-link" :title="p.description">
            <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path v-for="d in p.icon" :key="d" :d="d" /></svg>{{ p.label }}
          </RouterLink>
          <a v-if="canAdmin" :href="adminUrl" target="_blank" rel="noopener noreferrer" class="jump-link admin-shortcut" aria-label="Open Ember Admin">
            <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path v-for="d in ADMIN_ICON" :key="d" :d="d" /></svg>Admin ↗
          </a>
        </nav>
      </section>
    </div>
  </PageLayout>
</template>

<style scoped>
.board { display: flex; flex-direction: column; gap: 16px; }
a { color: inherit; text-decoration: none; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.hello { display: flex; align-items: center; gap: 16px; min-width: 0; overflow-wrap: anywhere; }
.flame { width: 32px; height: 56px; flex: none; fill: var(--accent); transform-origin: 50% 90%; animation: ember-flicker 2.6s ease-in-out infinite; }
@keyframes ember-flicker { 30% { transform: scale(1.04, 1.08) skewX(-2deg); } 60% { transform: scale(0.98, 1.02) skewX(2deg); } }
h3 { margin: 0; font-size: 1.5rem; line-height: 1.25; }
.hello p { margin: 0; color: var(--muted); }

.ask { display: flex; align-items: center; gap: 8px; padding: 8px 8px 8px 16px; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--bg); }
.ask:has(input:focus) { outline: 2px solid var(--accent); outline-offset: 2px; }
.ask input { flex: 1; min-width: 0; border: 0; outline: 0; background: none; color: inherit; font: inherit; }
.send { display: grid; place-items: center; flex: none; width: 40px; height: 40px; padding: 0; border: 0; border-radius: var(--radius-full); background: var(--accent); color: var(--accent-contrast); cursor: pointer; }
.send:disabled { opacity: 0.4; cursor: not-allowed; }
.ask-error { margin: 8px 0 0; color: var(--danger); font-size: 0.85rem; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
.chips button { height: 32px; padding: 0 16px; border: 1px solid var(--border); border-radius: var(--radius-full); background: none; color: var(--muted); font: inherit; font-size: 0.875rem; cursor: pointer; }
.chips button:hover { color: var(--text); background: var(--bg); }

h4 { display: flex; align-items: baseline; justify-content: space-between; margin: 0 0 8px; color: var(--muted); font-size: 0.875rem; font-weight: 600; }
h4 a { color: var(--accent); font-size: 0.75rem; }
.two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.two > section { display: flex; flex-direction: column; min-width: 0; }
.two .card { display: flex; flex: 1; flex-direction: column; }
.card { overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg); }
.row { display: flex; flex: 1; align-items: center; gap: 16px; min-height: 48px; padding: 0 16px; }
.row + .row { border-top: 1px solid var(--border); }
.row:hover, .tile:hover { background: color-mix(in srgb, var(--text) 6%, transparent); }
.row:focus-visible, .tile:focus-visible { outline-offset: -2px; }
.row b { flex: 1; min-width: 0; overflow: hidden; font-size: 0.875rem; font-weight: 500; text-overflow: ellipsis; white-space: nowrap; }
small { color: var(--muted); font-size: 0.75rem; }
.none { margin: 0; padding: 16px; color: var(--muted); font-size: 0.875rem; }
.limits { justify-content: center; gap: 16px; padding: 16px; }
.limits .none { padding: 0; }
.limits p:not(.none) { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin: 0 0 8px; font-size: 0.875rem; }
.bar { height: 8px; overflow: hidden; border-radius: var(--radius-full); background: var(--surface); }
.bar i { display: block; height: 100%; border-radius: var(--radius-full); background: var(--accent); }

.stats { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); }
.tile { display: flex; flex-direction: column; min-width: 0; padding: 8px 16px; }
.tile + .tile { border-left: 1px solid var(--border); }
.tile strong { font-size: 1.5rem; line-height: 1.25; overflow-wrap: anywhere; }
.tile.warn strong { color: var(--accent); }

.jump { display: grid; grid-template-columns: repeat(auto-fill, minmax(176px, 1fr)); gap: 8px; }
.jump-link { display: flex; align-items: center; gap: 8px; min-width: 0; height: 48px; padding: 0 16px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); font-size: 0.875rem; white-space: nowrap; overflow: hidden; }
.jump-link svg { width: 24px; height: 24px; flex: none; color: var(--muted); }
.jump-link:hover { border-color: var(--accent); }
.jump-link:hover svg { color: var(--accent); }
.send svg { width: 24px; height: 24px; }
.row:active, .tile:active, .jump-link:active, .chips button:active, .send:active:not(:disabled) { transform: scale(0.98); }

@media (max-width: 767px) {
  .two { grid-template-columns: minmax(0, 1fr); }
  .stats { grid-auto-flow: row; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .tile:nth-child(odd) { border-left: 0; }
  .tile:nth-child(n + 3) { border-top: 1px solid var(--border); }
  .jump { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .flame { width: 24px; height: 40px; }
  h3 { font-size: 1.25rem; }
  .send { width: 44px; height: 44px; }
  .chips button { height: 44px; }
}
</style>

<!-- Not scoped: these name the two ends of the ask transition, one on each page, and only while it runs. -->
<style>
html.ask-go .overview .ask, html.ask-go .composer .box { view-transition-name: ember-ask; }
html.ask-go::view-transition-group(ember-ask) { animation-duration: 0.5s; animation-timing-function: cubic-bezier(0.2, 0.8, 0.2, 1); }
html.ask-go::view-transition-old(ember-ask), html.ask-go::view-transition-new(ember-ask) { height: 100%; }
html.ask-go::view-transition-old(root) { animation: ask-out 0.2s ease-in both; }
html.ask-go::view-transition-new(root) { animation: ask-in 0.4s 0.1s cubic-bezier(0.2, 0.8, 0.2, 1) both; }
@keyframes ask-out { to { opacity: 0; } }
@keyframes ask-in { from { opacity: 0; transform: translateY(16px); } }
</style>
