<script setup lang="ts">
// The app's left rail: one icon per page the account may open (the name shows
// on hover or keyboard focus), then theme, account and log out. Visitors on
// the login pages get just the wordmark and the theme button. The account's own
// arrangement applies to the header, middle and footer page groups.
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { ticketsClient } from "../../features/tickets/api/TicketsClient";
import { RouterLink, useRoute } from "vue-router";
import AccountMenu from "./AccountMenu.vue";
import UsageMeter from "../../features/usage/components/UsageMeter.vue";
import EmberLogo from "./EmberLogo.vue";
import { usePolling } from "../../composables/time/usePolling";
import { THEME_LABELS, useTheme } from "@citadel/ui";
import ThemeIcon from "./ThemeIcon.vue";
import { NAV_PAGES, OVERVIEW_ICON, PROFILE_ICON, visiblePages, type NavPage } from "../../router/pages";
import { usePageVisibilityStore } from "../../stores/navigation/pageVisibility";
import { useLogout } from "../../composables/useLogout";
import { useSidebar } from "../../composables/useSidebar";
import { useAuthStore } from "../../stores/auth";
import { useNavPrefsStore } from "../../stores/navigation/navPrefs";
import { ADMIN_ACCESS_PERMISSIONS, emberAdminUrl } from "../../utils/navigation/adminLink";
import { dropPage, railPages, setHidden, setPlacement } from "../../utils/navigation/navArrangement";
import PopupMenu from "../ui/menus/PopupMenu.vue";
import { pointBelow, pointFromContext, type MenuPoint } from "../ui/menus/menuPoint";
import type { MenuItem } from "../ui/menus/menuTypes";

const props = defineProps<{ compact?: boolean }>();
const { theme, next, cycle } = useTheme();
const { expanded } = useSidebar(() => !!props.compact);
const auth = useAuthStore();
const ticketUnread = ref(0);
let unreadSeq = 0;
async function refreshUnread(): Promise<void> {
  const seq = ++unreadSeq;
  const accountId = auth.account?.id;
  if (!accountId || auth.needsVerification || !auth.hasPermission("tickets.create")) {
    ticketUnread.value = 0;
    return;
  }
  if (document.hidden) return;
  try {
    const count = await ticketsClient.unreadCount();
    if (seq === unreadSeq && auth.account?.id === accountId) ticketUnread.value = count;
  } catch { /* Keep navigation usable while support is unavailable. */ }
}
watch(() => [auth.account?.id, auth.needsVerification, auth.hasPermission("tickets.create")], () => {
  ticketUnread.value = 0;
  void refreshUnread();
}, { immediate: true });
usePolling(refreshUnread, 30_000);
onMounted(() => window.addEventListener("tickets-seen", refreshUnread));
onUnmounted(() => {
  ++unreadSeq;
  window.removeEventListener("tickets-seen", refreshUnread);
});
const pageVisibility = usePageVisibilityStore();
const route = useRoute();

const adminUrl = emberAdminUrl();
const canAdmin = computed(() => ADMIN_ACCESS_PERMISSIONS.some(auth.hasPermission));
const canBrowse = computed(() => auth.account !== null && !auth.needsVerification);
const navPrefs = useNavPrefsStore();
// Wide screens with the app header: the sidebar names each page when expanded. The header holds the logo and account menu.
const labeled = computed(() => canBrowse.value && expanded.value);
// These pages live in the account menu, in two groups, outside the account's
// pin/reorder/hide arrangement; an administrator's hide list still removes them.
const MENU_GROUPS = [["/capabilities", "/agents"], ["/usage", "/settings"]];
// Chat sits in the header under the wordmark, not in the arrangement either.
const HEADER_PAGE = "/";
const MENU_PAGES = [...MENU_GROUPS.flat(), HEADER_PAGE];
const openPages = computed(() =>
  canBrowse.value && pageVisibility.ready ? visiblePages((p) => auth.hasPermission(p), pageVisibility.hidden) : [],
);
const menuGroups = computed(() =>
  MENU_GROUPS.map((group) => group.flatMap((to) => openPages.value.filter((p) => p.to === to))).filter((g) => g.length > 0),
);
// Nothing is drawn until the arrangement has loaded, so the icons don't jump.
const railCandidates = computed(() => openPages.value.filter((p) => !MENU_PAGES.includes(p.to)));
const hiddenPages = computed(() => navPrefs.ready ? railCandidates.value.filter(page => navPrefs.prefs.hidden.includes(page.to)) : []);
const pages = computed(() =>
  navPrefs.ready
    ? railPages(railCandidates.value, navPrefs.prefs)
    : { pinned: [], rest: [], footer: [] },
);
const chatPage = computed(() => openPages.value.find((p) => p.to === HEADER_PAGE));
const railOrder = computed(() => [...pages.value.pinned, ...pages.value.rest, ...pages.value.footer].map((page) => page.to));
const hasPages = computed(() => railOrder.value.length + hiddenPages.value.length > 0);
const HOLD_MS = 1500;
const pulling = ref<string | null>(null);
const grabbed = ref<string | null>(null);
const over = ref<string | null>(null);
const lift = ref<{ page: NavPage; box: DOMRect; dx: number; dy: number; moving: boolean } | null>(null);
let press: { pointerId: number; x: number; y: number; timer: number; slots: { path: string; box: DOMRect }[] } | null = null;
let suppressClick = false;
const menu = shallowRef<(MenuPoint & { path?: string }) | null>(null);
const menuItems = computed<MenuItem[]>(() => {
  const path = menu.value?.path;
  if (!path) return hiddenPages.value.map(page => ({ id: page.to, label: page.label }));
  const header = navPrefs.prefs.pinned.includes(path);
  const footer = navPrefs.prefs.footer?.includes(path) ?? false;
  return [
    { id: "pinned", label: "Pin to header", disabled: header },
    { id: "footer", label: "Pin to footer", disabled: footer },
    ...(header || footer ? [{ id: "rest", label: "Unpin" }] : []),
    { id: "hide", label: "Hide" },
  ];
});

function openPageMenu(event: MouseEvent, path: string): void {
  if (press) return;
  menu.value = { ...pointFromContext(event), path };
}

function closeMenu(): void {
  menu.value?.trigger?.focus();
  menu.value = null;
}

function openHiddenMenu(event: MouseEvent): void {
  if (menu.value && !menu.value.path) closeMenu();
  else menu.value = pointBelow(event.currentTarget as HTMLElement);
}

function chooseMenuItem(action: string): void {
  const target = menu.value;
  if (!target) return;
  const nav = target.trigger?.parentElement;
  closeMenu();
  const path = target.path ?? action;
  if (!target.path) {
    if (!hiddenPages.value.some(page => page.to === path)) return;
    void navPrefs.update(setHidden(NAV_PAGES, navPrefs.prefs, path, false));
  } else if (!railOrder.value.includes(path)) return;
  else if (action === "hide") void navPrefs.update(setHidden(NAV_PAGES, navPrefs.prefs, path, true));
  else if (action === "pinned" || action === "footer" || action === "rest") {
    void navPrefs.update(setPlacement(NAV_PAGES, navPrefs.prefs, path, action));
  }
  void nextTick(() => {
    const link = [...(nav?.querySelectorAll<HTMLElement>("[data-rail-page]") ?? [])].find(item => item.dataset.railPage === path);
    (link ?? nav?.querySelector<HTMLElement>(".restore-pages"))?.focus();
  });
}

const previewRows = computed(() => {
  const from = grabbed.value;
  const to = over.value;
  const { pinned, rest, footer } = from && to
    ? railPages(railCandidates.value, dropPage(NAV_PAGES, navPrefs.prefs, from, to))
    : pages.value;
  return [
    ...pinned, ...(pinned.length && rest.length ? ["header-divider" as const] : []), ...rest,
    ...(footer.length || hiddenPages.value.length ? ["footer-start" as const] : []), ...footer,
  ];
});

function cancelReorder(): void {
  if (press) window.clearTimeout(press.timer);
  press = null;
  pulling.value = grabbed.value = over.value = null;
  lift.value = null;
}

function startReorder(event: PointerEvent, path: string): void {
  if (event.button !== 0 || !event.isPrimary) return;
  cancelReorder();
  suppressClick = false;
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const link = event.currentTarget as HTMLElement;
  const box = link.getBoundingClientRect();
  pulling.value = path;
  const timer = window.setTimeout(() => {
    const page = railCandidates.value.find((item) => item.to === path);
    const nav = link.parentElement;
    if (!press || !page || !nav) return;
    // Measure once so items moving under the pointer cannot change its target.
    press.slots = [...nav.querySelectorAll<HTMLElement>("[data-rail-page]")]
      .map((item) => ({ path: item.dataset.railPage!, box: item === link ? box : item.getBoundingClientRect() }));
    pulling.value = null;
    grabbed.value = path;
    lift.value = { page, box, dx: 0, dy: 0, moving: false };
    suppressClick = true;
  }, HOLD_MS);
  press = { pointerId: event.pointerId, x: event.clientX, y: event.clientY, timer, slots: [] };
}

function targetAt(event: PointerEvent): string | null {
  const slots = press?.slots ?? [];
  const { clientX: x, clientY: y } = event;
  const slot = slots.find(({ box }) => x >= box.left && x <= box.right && y >= box.top - 2 && y <= box.bottom + 2);
  return slot && slot.path !== grabbed.value ? slot.path : null;
}

function trackReorder(event: PointerEvent): void {
  if (press?.pointerId !== event.pointerId) return;
  const dx = event.clientX - press.x;
  const dy = event.clientY - press.y;
  if (lift.value) {
    Object.assign(lift.value, { dx, dy, moving: lift.value.moving || Math.hypot(dx, dy) > 4 });
    over.value = targetAt(event);
  } else if (Math.hypot(dx, dy) > 8) cancelReorder();
}

function saveReorder(from: string, to: string): void {
  if (!railOrder.value.includes(from) || !railOrder.value.includes(to)) return;
  void navPrefs.update(dropPage(NAV_PAGES, navPrefs.prefs, from, to));
}

function finishReorder(event: PointerEvent): void {
  if (press?.pointerId !== event.pointerId) return;
  const from = grabbed.value;
  const to = from && targetAt(event);
  cancelReorder();
  if (from && to) saveReorder(from, to);
}

function cancelPointer(event: PointerEvent): void {
  if (press?.pointerId === event.pointerId) cancelReorder();
}

function blockReorderClick(event: MouseEvent): void {
  if (!suppressClick || event.detail === 0) return;
  suppressClick = false;
  event.preventDefault();
  event.stopImmediatePropagation();
}

function moveWithKeys(event: KeyboardEvent, path: string): void {
  if (!event.altKey || (event.key !== "ArrowUp" && event.key !== "ArrowDown")) return;
  event.preventDefault();
  const target = railOrder.value[railOrder.value.indexOf(path) + (event.key === "ArrowUp" ? -1 : 1)];
  if (!target) return;
  const nav = (event.currentTarget as HTMLElement).parentElement;
  saveReorder(path, target);
  void nextTick(() => [...(nav?.querySelectorAll<HTMLElement>("[data-rail-page]") ?? [])]
    .find(link => link.dataset.railPage === path)?.focus());
}

function cancelWithEscape(event: KeyboardEvent): void {
  if (event.key === "Escape") cancelReorder();
}

watch(() => [auth.account?.id, canBrowse.value, expanded.value], () => {
  cancelReorder();
  menu.value = null;
});
onMounted(() => {
  window.addEventListener("pointermove", trackReorder);
  window.addEventListener("pointerup", finishReorder);
  window.addEventListener("pointercancel", cancelPointer);
  window.addEventListener("blur", cancelReorder);
  window.addEventListener("resize", cancelReorder);
  window.addEventListener("keydown", cancelWithEscape);
});
onUnmounted(() => {
  cancelReorder();
  window.removeEventListener("pointermove", trackReorder);
  window.removeEventListener("pointerup", finishReorder);
  window.removeEventListener("pointercancel", cancelPointer);
  window.removeEventListener("blur", cancelReorder);
  window.removeEventListener("resize", cancelReorder);
  window.removeEventListener("keydown", cancelWithEscape);
});

// Narrow screens show a fixed bar instead: Overview, Capabilities, Chat in the
// middle, Usage, Profile. Only the permissions gate it; the arrangement does not.
interface Tab {
  to: string;
  label: string;
  icon: string[];
  /** Draw the Ember logo instead of the icon. */
  logo?: boolean;
}
const tabs = computed(() => {
  const open = new Map(visiblePages((p) => auth.hasPermission(p), pageVisibility.hidden).map((p) => [p.to, p]));
  const page = (to: string): Tab | undefined => {
    const p = open.get(to);
    return p && { to: p.to, label: p.label, icon: p.icon };
  };
  const left: Tab[] = [{ to: "/overview", label: "Overview", icon: OVERVIEW_ICON, logo: true }];
  const right: Tab[] = [{ to: "/account", label: "Profile", icon: PROFILE_ICON }];
  const capabilities = page("/capabilities");
  const usage = page("/usage");
  if (capabilities) left.push(capabilities);
  if (usage) right.unshift(usage);
  const chat = page("/");
  return [...left, ...(chat ? [chat] : []), ...right];
});

// Child routes keep their parent page marked in the rail.
function isOpenedFromHere(to: string): boolean {
  return (
    (to === "/" && route.name === "chat-id") ||
    (to === "/brain" && route.path.startsWith("/brain/")) ||
    (to === "/tickets" && route.path.startsWith("/tickets/")) ||
    (to === "/capabilities" && route.name === "capability-page")
  );
}

const logout = useLogout();
</script>

<template>
  <aside id="app-sidebar" class="rail" :class="{ labeled, 'with-header': canBrowse }" aria-label="Ember">
    <RouterLink v-if="canBrowse" to="/overview" class="wordmark" data-label="Overview" aria-label="Ember - overview of every page"><EmberLogo /></RouterLink>
    <span v-else class="wordmark" role="img" aria-label="Ember"><EmberLogo /></span>

    <nav v-if="canBrowse" class="tabs" aria-label="Main pages">
        <RouterLink
          v-for="t in tabs"
          :key="t.to"
          :to="t.to"
          :aria-label="t.label"
          :class="{ chat: t.to === '/', current: isOpenedFromHere(t.to) }"
        >
          <EmberLogo v-if="t.logo" class="tab-logo" />
          <svg class="line-icon" v-else viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
            <path v-for="d in t.icon" :key="d" :d="d" />
          </svg>
          <span class="tab-label">{{ t.label }}</span>
        </RouterLink>
    </nav>

    <nav v-if="chatPage" class="header" aria-label="Chat">
      <RouterLink :to="chatPage.to" :data-label="chatPage.label" :aria-label="chatPage.label" :class="{ current: isOpenedFromHere(chatPage.to) }">
        <svg class="line-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <path v-for="d in chatPage.icon" :key="d" :d="d" />
        </svg>
        <span class="label" aria-hidden="true">{{ chatPage.label }}</span>
      </RouterLink>
    </nav>
    <span v-if="chatPage && hasPages" class="divider" aria-hidden="true" />

    <TransitionGroup v-if="hasPages" tag="nav" name="rail-reorder" class="pages" :class="{ reordering: grabbed }"
      :style="{ '--sidebar-hold-duration': `${HOLD_MS}ms` }" aria-label="Pages">
      <template v-for="p in previewRows" :key="typeof p === 'string' ? p : p.to">
        <span v-if="p === 'header-divider'" class="divider" aria-hidden="true" />
        <template v-else-if="p === 'footer-start'">
          <button v-if="hiddenPages.length" type="button" class="footer-start restore-pages" aria-label="Show hidden pages"
            data-label="Show hidden pages" aria-haspopup="menu" :aria-expanded="menu !== null && !menu.path"
            @pointerdown.stop @click="openHiddenMenu">
            <svg class="line-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
            <span class="label" aria-hidden="true">Hidden pages</span>
          </button>
          <span v-else class="footer-start" aria-hidden="true" />
        </template>
        <RouterLink
          v-else
          :to="p.to"
          :data-label="p.label"
          :data-rail-page="p.to"
          :aria-label="p.to === '/tickets' && ticketUnread ? `${p.label}, ${ticketUnread} unread` : p.label"
          aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown"
          :class="{ current: isOpenedFromHere(p.to), grabbed: grabbed === p.to, pulling: pulling === p.to }"
          @pointerdown="startReorder($event, p.to)"
          @dragstart.prevent
          @contextmenu.prevent="openPageMenu($event, p.to)"
          @click.capture="blockReorderClick"
          @keydown="moveWithKeys($event, p.to)"
        >
          <svg class="line-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
            <path v-for="d in p.icon" :key="d" :d="d" />
          </svg>
          <span class="label" aria-hidden="true">{{ p.label }}</span>
          <span v-if="p.to === '/tickets' && ticketUnread" class="ticket-count">{{ ticketUnread }}</span>
        </RouterLink>
      </template>
    </TransitionGroup>
    <PopupMenu v-if="menu" :key="menu.path ?? 'hidden'" :items="menuItems" :x="menu.x" :y="menu.y"
      :label="menu.path ? 'Sidebar page actions' : 'Show hidden pages'" @select="chooseMenuItem" @close="closeMenu" />
    <Teleport to="body">
      <Transition name="rail-lift">
        <div v-if="lift" class="rail-drag" aria-hidden="true" :class="{ labeled, moving: lift.moving }"
          :style="{ left: `${lift.box.left}px`, top: `${lift.box.top}px`, width: `${lift.box.width}px`, height: `${lift.box.height}px`, translate: `${lift.dx}px ${lift.dy - 5}px` }">
          <div class="rail-drag-card">
            <svg class="line-icon" viewBox="0 0 24 24" width="20" height="20">
              <path v-for="d in lift.page.icon" :key="d" :d="d" />
            </svg>
            <span v-if="labeled" class="label">{{ lift.page.label }}</span>
            <span v-if="lift.page.to === '/tickets' && ticketUnread" class="ticket-count">{{ ticketUnread }}</span>
          </div>
        </div>
      </Transition>
    </Teleport>

    <div class="bottom">
      <UsageMeter v-if="auth.account && canBrowse" :details-link="menuGroups.some((g) => g.some((p) => p.to === '/usage'))" />
      <AccountMenu
        v-if="auth.account"
        :username="auth.account.username"
        :email="auth.account.email"
        :groups="menuGroups"
        :admin-url="canAdmin ? adminUrl : null"
        @logout="logout"
      />
      <button
        v-else-if="!auth.account"
        type="button"
        class="theme"
        :data-label="`Theme: ${THEME_LABELS[theme]}`"
        :aria-label="`Theme: ${THEME_LABELS[theme]}. Switch to ${THEME_LABELS[next()]}`"
        @click="cycle"
      >
        <ThemeIcon :theme="theme" />
      </button>
    </div>
  </aside>
</template>

<style scoped>
.ticket-count { position: absolute; top: 0; right: 0; min-width: 16px; padding: 0 3px; border-radius: var(--radius-full); background: var(--accent); color: var(--accent-contrast); font-size: 0.7em; text-align: center; }
.rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  width: 52px;
  flex-shrink: 0;
  padding: 10px 0;
  border-right: 1px solid var(--border);
  background: var(--surface);
  /* Above the page, so the hover labels can overlap it. */
  position: relative;
  z-index: 30;
}
nav {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  margin-top: 8px;
}
/* Between the pinned pages and the rest. */
.divider {
  width: 20px;
  height: 1px;
  margin: 2px 0;
  background: var(--border);
}
.bottom {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  margin-top: auto;
}
.wordmark {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  text-decoration: none;
}
.wordmark svg {
  width: 100%;
  height: 100%;
}

/* One shape for every control in the rail. */
nav a,
.restore-pages,
.theme {
  position: relative;
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  padding: 0;
  border: none;
  border-radius: var(--radius-md);
  cursor: pointer;
  color: var(--muted);
  background: transparent;
  text-decoration: none;
  font-size: 0.85em;
  font-weight: 600;
}
nav a:hover,
.restore-pages:hover,
.theme:hover {
  color: var(--text);
  background: var(--bg);
}
.pages { flex: 1; }
.pages .footer-start { margin-top: auto; }
.pages a { touch-action: none; user-select: none; -webkit-touch-callout: none; }
.pages a.pulling, .pages.reordering, .pages.reordering a { cursor: grabbing; }
.pages a.pulling { background: var(--bg); animation: rail-pull var(--sidebar-hold-duration) ease-in-out both; }
.pages.reordering a:not(.grabbed) { animation: rail-shake 180ms ease-in-out infinite alternate; }
.pages.reordering a:not(.grabbed):nth-of-type(even) { animation-direction: alternate-reverse; }
.pages a.grabbed { opacity: 0.35; background: var(--bg); outline: 1px dashed var(--muted); outline-offset: -1px; }
.pages a.grabbed::after, .pages a.pulling::after, .pages.reordering a::after { content: none; }
.rail-reorder-move { transition: transform 200ms cubic-bezier(.2, .75, .25, 1); }
.rail-drag { position: fixed; z-index: 45; pointer-events: none; }
.rail-drag-card {
  position: relative;
  display: grid;
  place-items: center;
  height: 100%;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--text);
  box-shadow: 0 4px 12px rgb(0 0 0 / 20%);
  transform: scale(1.045);
  transition: transform 160ms ease-out;
  animation: rail-shake 360ms ease-in-out infinite alternate;
}
.rail-drag.moving .rail-drag-card { animation: none; }
.rail-drag.labeled .rail-drag-card { display: flex; justify-content: flex-start; gap: 12px; padding-inline: 9px; }
.rail-drag .label { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: .85rem; font-weight: 500; }
.rail-drag.labeled .ticket-count { position: static; margin-inline-start: auto; }
.rail-lift-enter-active, .rail-lift-leave-active { transition: opacity 140ms ease; }
.rail-lift-enter-from, .rail-lift-leave-to { opacity: 0; }
@keyframes rail-shake {
  from { translate: -1px 0; rotate: -1.8deg; }
  to { translate: 1px 0; rotate: 1.8deg; }
}
@keyframes rail-pull {
  0% { translate: 0 0; rotate: 0deg; }
  24% { translate: 0 -3px; rotate: -1.1deg; }
  41% { translate: 0 -1px; rotate: .8deg; }
  66% { translate: 0 -5px; rotate: -1.6deg; }
  80% { translate: 0 -3px; rotate: 1.1deg; }
  100% { translate: 0 -5px; rotate: 0deg; }
}
nav a.router-link-exact-active,
nav a.current {
  color: var(--text);
  background: var(--bg);
  box-shadow: inset 2px 0 0 var(--accent);
}
:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

/* The page name, beside the icon, on hover or keyboard focus. */
[data-label]:hover::after,
[data-label]:focus-visible::after {
  content: attr(data-label);
  position: absolute;
  left: calc(100% + 8px);
  top: 50%;
  transform: translateY(-50%);
  padding: 4px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  white-space: nowrap;
  font-size: 0.85rem;
  font-weight: 400;
  color: var(--text);
  background: var(--surface);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
  pointer-events: none;
}

/* Wide screens with the app header: the header holds the logo and account menu, and the sidebar
   names each page while expanded (the header toggle folds it back to icons). */
.label { display: none; }
@media (min-width: 768px) {
  .rail.with-header .wordmark { display: none; }
  .rail.labeled { width: 210px; align-items: stretch; padding: 10px 8px; }
  .rail.labeled nav { align-items: stretch; gap: 2px; margin-top: 0; }
  .rail.labeled nav a, .rail.labeled .restore-pages { display: flex; justify-content: flex-start; gap: 12px; width: auto; padding: 0 10px; }
  .rail.labeled .label { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 0.85rem; font-weight: 500; }
  .rail.labeled .divider { width: auto; margin: 6px 4px; }
  .rail.labeled .ticket-count { position: static; margin-inline-start: auto; }
  .rail.labeled [data-label]:hover::after, .rail.labeled [data-label]:focus-visible::after { content: none; }
}

/* The narrow-screen bar only; the column above is for wide screens. */
.tabs {
  display: none;
}

/* Labeled tabs stay inside the bar, leaving the composer its full height. */
@media (max-width: 767px) {
  .rail {
    flex-direction: row;
    width: 100%;
    height: var(--rail-height);
    padding: 4px 8px env(safe-area-inset-bottom, 0px);
    border-right: none;
    border-top: 1px solid var(--border);
    background: var(--bg);
  }
  .wordmark, .header, .divider, .pages, .bottom { display: none; }
  .tabs {
    display: flex;
    flex: 1;
    flex-direction: row;
    align-items: center;
    height: 100%;
    margin: 0;
    gap: 4px;
  }
  .tabs a {
    flex: 1;
    min-width: 0;
    width: auto;
    height: 44px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 3px;
    font-weight: 400;
    box-shadow: none;
  }
  .tabs a .tab-logo { width: 22px; height: 22px; }
  .tab-label { font-size: 0.65rem; line-height: 1.2; }
  .tabs a.router-link-exact-active, .tabs a.current {
    color: var(--accent);
    background: color-mix(in srgb, var(--accent) 10%, var(--bg));
    box-shadow: none;
  }
}
</style>
