<script setup lang="ts">
// The compact full-width header of the wide layout, as in the admin apps: the sidebar
// toggle, the Ember mark, the current page's name, and the help button on the right.
// The usage ring and account menu sit at the bottom of the sidebar.
// Narrow screens use the bottom bar instead, so this is hidden there.
import { computed, onBeforeUnmount, watch } from "vue";
import { useRoute } from "vue-router";
import { useHeaderHelp } from "@citadel/ui";
import { RouterLink } from "vue-router";
import EmberTitle from "../auth/EmberTitle.vue";
import UsageMeter from "../../features/usage/components/UsageMeter.vue";
import { useSidebar } from "../../composables/useSidebar";
import { NAV_PAGES } from "../../router/pages";
import { useAuthStore } from "../../stores/auth";

const auth = useAuthStore();
const route = useRoute();
const { expanded, toggle } = useSidebar();

// The header carries no help button, so pages keep their own help panel (`help.ready` stays false).
const help = useHeaderHelp();
onBeforeUnmount(() => { help.ready.value = false; help.open.value = false; });
watch(() => route.fullPath, () => { help.open.value = false; });

const EXTRA_TITLES: Record<string, string> = { "/overview": "Overview", "/account": "Account", "/more": "Profile" };
function labelFor(path: string): string {
  const extra = EXTRA_TITLES[path];
  if (extra) return extra;
  const match = NAV_PAGES.filter((p) => p.to === path || (p.to !== "/" && path.startsWith(`${p.to}/`))).sort((a, b) => b.to.length - a.to.length)[0];
  return match?.label ?? (path === "/" || path.startsWith("/chat") ? "Chat" : "");
}
/** Breadcrumbs: the section, then the page inside it when the path has a second segment. The last one is the current page. */
const crumbs = computed(() => {
  const path = route.path;
  const parts = path.split("/").filter(Boolean);
  const first = labelFor(parts.length ? `/${parts[0]}` : "/");
  const list: { label: string; to: string }[] = [];
  if (first) list.push({ label: first, to: parts.length ? `/${parts[0]}` : "/" });
  if (parts.length > 1) {
    const own = labelFor(path);
    const last = decodeURIComponent(parts[parts.length - 1]).replace(/[-_]/g, " ");
    list.push({ label: own && own !== first ? own : last.charAt(0).toUpperCase() + last.slice(1), to: path });
  }
  return list;
});
</script>

<template>
  <header class="app-header">
    <button
      type="button"
      class="toggle"
      aria-controls="app-sidebar"
      :aria-expanded="expanded"
      :title="expanded ? 'Collapse sidebar' : 'Expand sidebar'"
      aria-label="Sidebar"
      @click="toggle"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M9 5v14" /></svg>
    </button>
    <RouterLink to="/overview" class="brand" aria-label="Ember, overview"><EmberTitle /></RouterLink>
    <nav v-if="crumbs.length" class="crumbs" aria-label="Breadcrumb">
      <ol>
        <li v-for="(c, i) in crumbs" :key="c.to">
          <svg v-if="i" class="sep" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6" /></svg>
          <RouterLink :to="c.to" :aria-current="i === crumbs.length - 1 ? 'page' : undefined" :class="{ current: i === crumbs.length - 1 }">{{ c.label }}</RouterLink>
        </li>
      </ol>
    </nav>
    <div v-if="auth.account" class="header-controls"><UsageMeter variant="header" :details-link="true" /></div>
  </header>
</template>

<style scoped>
.app-header { position: relative; z-index: 31; display: flex; align-items: center; gap: 16px; flex-shrink: 0; height: 56px; padding: 0 8px; background: var(--bg); }
.toggle { display: grid; place-items: center; width: 40px; height: 40px; padding: 0; border: none; border-radius: var(--radius-md); background: transparent; color: var(--muted); cursor: pointer; transition: background 0.15s, transform 0.1s; }
.toggle:hover { background: var(--surface); color: var(--text); }
.toggle:active { transform: scale(0.94); }
.toggle svg { width: 24px; height: 24px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.brand { display: inline-block; flex: none; color: var(--text); font-family: "Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif; font-size: 24px; font-weight: 600; letter-spacing: 0.01em; line-height: 1; text-decoration: none; border-radius: var(--radius-md); cursor: pointer; transition: transform 0.1s; }
.brand:active { transform: scale(0.97); }
.brand:focus-visible { outline: 2px solid var(--accent); outline-offset: 8px; }
/* The title is vertically centred with the rest of the header: no headroom above the letters. */
.brand :deep(.ember-title) { padding-top: 0; }
.crumbs { min-width: 0; height: 24px; padding-inline-start: 16px; border-inline-start: 1px solid var(--border); }
.crumbs ol { display: flex; align-items: center; gap: 8px; height: 24px; margin: 0; padding: 0; list-style: none; white-space: nowrap; }
.crumbs li { display: flex; align-items: center; gap: 8px; min-width: 0; line-height: 24px; }
.crumbs a { overflow: hidden; text-overflow: ellipsis; color: var(--muted); font-size: 1rem; text-decoration: none; }
.crumbs a:hover { color: var(--text); }
.crumbs a.current { color: var(--text); font-weight: 600; }
.sep { width: 16px; height: 16px; flex: none; fill: none; stroke: var(--muted); stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.header-controls { display: flex; margin-inline-start: auto; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
@media (max-width: 767px) { .app-header { display: none; } }
</style>
