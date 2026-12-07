<script setup lang="ts">
// Portrait Profile tab: a plain page (no title bar) with the account card and every page that is not in the bottom bar.
// Each row opens its page; the page's own header has a back arrow.
import { computed } from "vue";
import { RouterLink } from "vue-router";
import { THEME_LABELS, useTheme } from "@citadel/ui";
import ThemeIcon from "../../components/layout/ThemeIcon.vue";
import { useLogout } from "../../composables/useLogout";
import { NAV_PAGES } from "../../router/pages";
import { useAuthStore } from "../../stores/auth";

const auth = useAuthStore();
const logout = useLogout();
const { theme, cycle } = useTheme();
const IN_BAR = ["/", "/brain", "/generator"];
const pages = computed(() => NAV_PAGES.filter((p) => !IN_BAR.includes(p.to) && (Array.isArray(p.permission) ? p.permission.some(auth.hasPermission) : auth.hasPermission(p.permission))));
const name = computed(() => auth.account?.username ?? "");
</script>

<template>
  <div class="profile">
    <RouterLink to="/account" class="card">
      <span class="avatar" aria-hidden="true">{{ name.charAt(0).toUpperCase() }}</span>
      <span class="who"><strong>{{ name }}</strong><small>{{ auth.account?.email }}</small></span>
    </RouterLink>
    <nav aria-label="Pages">
      <RouterLink v-for="p in pages" :key="p.to" :to="p.to" class="row">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path v-for="d in p.icon" :key="d" :d="d" /></svg>
        <span>{{ p.label }}</span>
      </RouterLink>
      <hr />
      <RouterLink to="/settings" class="row"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" /></svg><span>Settings</span></RouterLink>
      <RouterLink to="/account" class="row"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0z" /></svg><span>Profile details</span></RouterLink>
      <button type="button" class="row" @click="cycle"><ThemeIcon :theme="theme" /><span>Theme</span><span class="badge">{{ THEME_LABELS[theme] }}</span></button>
      <hr />
      <button type="button" class="row" @click="logout"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" /></svg><span>Log out</span></button>
    </nav>
  </div>
</template>

<style scoped>
.profile { flex: 1; min-height: 0; overflow-y: auto; padding: 16px; display: grid; align-content: start; gap: 16px; }
.card { display: flex; align-items: center; gap: 16px; padding: 16px; border-radius: var(--radius-lg); background: var(--surface); color: var(--text); text-decoration: none; }
.avatar { display: grid; place-items: center; width: 48px; height: 48px; border-radius: var(--radius-full); background: var(--accent); color: #fff; font-weight: 700; }
.who { display: grid; min-width: 0; }
.who small { overflow: hidden; text-overflow: ellipsis; color: var(--muted); }
nav { display: grid; }
.row { display: flex; align-items: center; gap: 16px; min-height: 48px; padding: 0 8px; border: none; border-radius: var(--radius-md); background: transparent; color: var(--text); font: inherit; text-align: start; text-decoration: none; cursor: pointer; }
.row:hover { background: var(--surface); }
.row svg { width: 24px; height: 24px; flex: none; fill: none; stroke: var(--muted); stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.badge { margin-inline-start: auto; padding: 2px 8px; border-radius: var(--radius-full); background: var(--surface); color: var(--muted); font-size: 0.75rem; }
hr { width: 100%; margin: 8px 0; border: none; border-top: 1px solid var(--border); }
</style>
