<script setup lang="ts">
// The rail's account button (avatar and name) and the menu it opens: the account's name and email,
// then Capabilities, Agents, Usage, Settings, Profile, the theme switch and Log out.
// It closes on Esc, a press outside, a route change or a choice; arrow keys move
// between the rows.
import { nextTick, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { useOutsideClose } from "../../composables/useOutsideClose";
import { THEME_LABELS, useTheme } from "@citadel/ui";
import ThemeIcon from "./ThemeIcon.vue";
import { PROFILE_ICON, type NavPage } from "../../router/pages";

defineProps<{
  username: string;
  email: string;
  /** Page rows listed first, in groups with a divider between them. */
  groups: NavPage[][];
  /** The rail is folded to icons: the name is clipped away, the avatar stays put. */
  collapsed?: boolean;
}>();
const emit = defineEmits<{ logout: [] }>();

const { theme, cycle } = useTheme();

const route = useRoute();
const open = ref(false);
const root = ref<HTMLElement | null>(null);
const trigger = ref<HTMLButtonElement | null>(null);

const items = (): HTMLElement[] => [...(root.value?.querySelectorAll<HTMLElement>("[role='menuitem']") ?? [])];

async function show(): Promise<void> {
  open.value = true;
  await nextTick();
  items()[0]?.focus();
}

function close(refocus = false): void {
  if (!open.value) return;
  open.value = false;
  if (refocus) void nextTick(() => trigger.value?.focus());
}

function toggle(): void {
  if (open.value) close();
  else void show();
}

function move(step: 1 | -1 | "first" | "last"): void {
  const all = items();
  if (all.length === 0) return;
  const at = all.indexOf(document.activeElement as HTMLElement);
  let next: number;
  if (step === "first") next = 0;
  else if (step === "last") next = all.length - 1;
  else if (at < 0) next = step === 1 ? 0 : all.length - 1;
  else next = (at + step + all.length) % all.length;
  all[next]!.focus();
}

function onKey(event: KeyboardEvent): void {
  const steps: Record<string, 1 | -1 | "first" | "last"> = { ArrowDown: 1, ArrowUp: -1, Home: "first", End: "last" };
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    close(true);
  } else if (event.key in steps) {
    event.preventDefault();
    move(steps[event.key]!);
  } else if (event.key === "Tab") {
    close();
  }
}

/** A capability's own page keeps Capabilities marked. */
const isCurrent = (to: string): boolean => to === "/capabilities" && route.name === "capability-page";

function logout(): void {
  close();
  emit("logout");
}

watch(() => route.fullPath, () => close());
useOutsideClose(root, open, () => close());
</script>

<template>
  <div ref="root" class="account-menu" @keydown="onKey">
    <button
      ref="trigger"
      type="button"
      class="account"
      :title="username"
      :aria-label="`${username} - account menu`"
      aria-haspopup="menu"
      :aria-expanded="open"
      @click="toggle"
    >
      <span class="avatar" aria-hidden="true">{{ username.charAt(0).toUpperCase() }}</span>
      <span class="name" :class="{ clipped: collapsed }" aria-hidden="true">{{ username }}</span>
    </button>

    <div v-if="open" class="menu" role="menu" :aria-label="`${username} - account menu`">
      <div class="who" role="presentation">
        <span class="avatar" aria-hidden="true">{{ username.charAt(0).toUpperCase() }}</span>
        <span class="ident"><b>{{ username }}</b><small>{{ email }}</small></span>
      </div>

      <template v-for="(group, i) in groups" :key="i">
        <hr v-if="i > 0" role="separator" />
        <RouterLink v-for="p in group" :key="p.to" :to="p.to" class="row" :class="{ current: isCurrent(p.to) }" role="menuitem">
          <svg class="line-icon" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path v-for="d in p.icon" :key="d" :d="d" /></svg>
          <span>{{ p.label }}</span>
        </RouterLink>
      </template>
      <hr v-if="groups.length" role="separator" />
      <RouterLink to="/account" class="row" role="menuitem">
        <svg class="line-icon" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path v-for="d in PROFILE_ICON" :key="d" :d="d" /></svg>
        <span>Profile</span>
      </RouterLink>
      <button type="button" class="row theme-row" role="menuitem" @click="cycle">
        <ThemeIcon :theme="theme" />
        <span>Theme</span>
        <span class="value badge">{{ THEME_LABELS[theme] }}</span>
      </button>

      <hr role="separator" />
      <button type="button" class="row logout" role="menuitem" @click="logout">
        <svg class="line-icon" viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
          <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" />
        </svg>
        <span>Log out</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.account-menu {
  position: relative;
}
.account {
  display: flex;
  align-items: center;
  gap: 16px;
  width: 100%;
  height: 40px;
  padding: 0 8px;
  border: none;
  border-radius: var(--radius-md);
  cursor: pointer;
  font: inherit;
  color: var(--muted);
  background: transparent;
  white-space: nowrap;
}
.account:hover,
.account[aria-expanded='true'] {
  color: var(--text);
  background: var(--surface);
}
.avatar {
  display: grid;
  flex: none;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: var(--radius-full);
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  color: var(--accent-contrast);
  background: var(--accent);
}
.name {
  overflow: hidden;
  text-overflow: ellipsis;
  clip-path: inset(0 0 0 0);
  transition: clip-path 0.3s cubic-bezier(0.2, 0.8, 0.2, 1);
}
.name.clipped { clip-path: inset(0 100% 0 0); }
.menu {
  position: absolute;
  z-index: 40;
  left: calc(100% + 8px);
  bottom: 0;
  width: 256px;
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--surface);
  animation: menu-in 0.18s cubic-bezier(0.2, 0.8, 0.2, 1);
}
@keyframes menu-in { from { opacity: 0; transform: translateY(4px); } }
.who {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  padding: 8px;
  border-bottom: 1px solid var(--border);
}
.ident { display: flex; flex-direction: column; min-width: 0; }
.ident b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ident small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; color: var(--muted); }
.row {
  display: flex;
  align-items: center;
  gap: 16px;
  width: 100%;
  height: 40px;
  padding: 0 8px;
  border: none;
  border-radius: var(--radius-md);
  cursor: pointer;
  text-align: left;
  text-decoration: none;
  font: inherit;
  color: var(--text);
  background: transparent;
}
.row:hover,
.row:focus-visible {
  outline: none;
  background: var(--bg);
}
.row:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.row:active { transform: scale(0.98); }
.row.router-link-exact-active,
.row.current {
  color: var(--accent);
}
.row svg { color: var(--muted); }
.row.router-link-exact-active svg,
.row.current svg { color: var(--accent); }
.value {
  margin-left: auto;
  font-size: 12px;
  color: var(--muted);
}
.badge { padding: 2px 8px; border-radius: var(--radius-full); background: var(--bg); }
hr {
  margin: 8px 0;
  border: none;
  border-top: 1px solid var(--border);
}
svg {
  flex-shrink: 0;
}
.account:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
</style>
