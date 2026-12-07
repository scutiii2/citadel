<script setup lang="ts">
import { storeToRefs } from "pinia";
import { computed, onBeforeUnmount, onMounted, provide, ref, watch } from "vue";
import { RouterView, useRoute, useRouter } from "vue-router";
import AppHeader from "./components/layout/AppHeader.vue";
import NavRail from "./components/layout/NavRail.vue";
import { usePageVisibilityStore } from "./stores/navigation/pageVisibility";
import { useAuthStore } from "./stores/auth";
import { onServerLost } from "./utils/server";

const auth = useAuthStore();
usePageVisibilityStore();
const { account } = storeToRefs(auth);
const route = useRoute();
const router = useRouter();
// The wide layout's header shows for a signed-in, verified account, the same condition as the sidebar's pages.
// Login, register and connect are full-page: no sidebar, no header.
const bare = computed(() => Boolean(route.meta.guestOnly || route.meta.connect || route.meta.legal));
// A thin bar at the top shows that a link or button press is still loading its page.
const navigating = ref(false);
const stopStart = router.beforeEach(() => void (navigating.value = true));
// Login <-> register: the card box stays, its content fades, and its height eases to the next form's height.
let fromHeight = 0;
function card(el: Element): HTMLElement | null {
  return el.matches(".auth-page") ? el.querySelector<HTMLElement>(".card") : null;
}
function beforeLeave(el: Element): void {
  fromHeight = card(el)?.getBoundingClientRect().height ?? 0;
}
function enter(el: Element, done: () => void): void {
  const box = card(el);
  const from = fromHeight;
  fromHeight = 0;
  if (!box || !from) return done();
  const to = box.getBoundingClientRect().height;
  box.style.height = `${from}px`;
  box.style.overflow = "hidden";
  void box.offsetHeight;
  box.style.transition = "height 0.35s cubic-bezier(0.2, 0.8, 0.2, 1)";
  box.style.height = `${to}px`;
  setTimeout(() => { box.style.height = box.style.transition = box.style.overflow = ""; done(); }, 360);
}
const stopEnd = router.afterEach(() => void (navigating.value = false));
const stopErr = router.onError(() => void (navigating.value = false));
onBeforeUnmount(() => { stopStart(); stopEnd(); stopErr(); });
// Portrait: a page opened from the Profile tab (or any page outside the bottom bar) gets a back arrow in its header.
const IN_BAR = ["/", "/brain", "/generator", "/more"];
const back = computed<(() => void) | null>(() =>
  bare.value || IN_BAR.includes(route.path) || route.path.startsWith("/chat")
    ? null
    : () => { if (window.history.state?.back === "/more") router.back(); else void router.push("/more"); },
);
provide("pageBack", back);
const hasHeader = computed(() => account.value !== null && !auth.needsVerification);

// Mobile Safari can leave 100dvh unchanged when its keyboard opens. Keep the
// entire shell in the visible area, including when focus pans that area.
const viewport = window.visualViewport;
const rootStyle = document.documentElement.style;
function updateViewport(): void {
  // Pinch zoom must keep the normal layout so users can pan around it.
  if (!viewport || viewport.scale !== 1) {
    rootStyle.removeProperty("--app-viewport-height");
    rootStyle.removeProperty("--app-viewport-top");
    return;
  }
  rootStyle.setProperty("--app-viewport-height", `${viewport.height}px`);
  rootStyle.setProperty("--app-viewport-top", `${viewport.offsetTop}px`);
}
onMounted(() => {
  updateViewport();
  viewport?.addEventListener("resize", updateViewport);
  viewport?.addEventListener("scroll", updateViewport);
});
onBeforeUnmount(() => {
  viewport?.removeEventListener("resize", updateViewport);
  viewport?.removeEventListener("scroll", updateViewport);
  rootStyle.removeProperty("--app-viewport-height");
  rootStyle.removeProperty("--app-viewport-top");
});

// The session can end mid-page (expired, or logged out elsewhere): any 401
// clears the account, and this sends the user back to the login page.
watch(account, (now) => {
  if (!now && !route.meta.guestOnly && !route.meta.public && !route.meta.legal && !route.meta.connect) void router.replace({ name: "login" });
});

// Windows app: when a call cannot reach the server, go back to the connect screen and return here after.
onServerLost(() => {
  if (route.meta.connect) return;
  void router.replace({ name: "connect", query: { redirect: route.fullPath } });
});
</script>

<template>
  <div class="frame" :class="{ 'has-header': hasHeader }">
    <div v-if="navigating" class="nav-bar" aria-hidden="true"></div>
    <AppHeader v-if="hasHeader" />
    <div class="shell">
    <NavRail v-if="!bare" />
    <main class="page" :class="{ 'has-tabs': account && !auth.needsVerification, framed: !bare }">
      <!-- KeepAlive: switching to Tools and back keeps the chat (and a turn in
           flight) intact.
           Keyed by account so a
           different user never gets the previous user's cached pages. -->
      <RouterView v-slot="{ Component }">
        <Transition name="auth" :css="bare" mode="out-in" @before-leave="beforeLeave" @enter="enter">
          <KeepAlive :key="account?.id ?? 'guest'" include="ChatView,CapabilitiesView">
            <component :is="Component" />
          </KeepAlive>
        </Transition>
      </RouterView>
    </main>
    </div>
  </div>
</template>

<style scoped>
.nav-bar {
  position: fixed;
  top: 0;
  left: 0;
  z-index: 100;
  height: 3px;
  background: var(--accent);
  animation: nav-bar 1.2s ease-out forwards;
}
@keyframes nav-bar { from { width: 0; } to { width: 90%; } }
.frame {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}
.shell {
  display: flex;
  flex: 1;
  min-height: 0;
}
/* Fills what the rail leaves; each view manages its own scrolling. */
.page {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

/* Wide: the page sits in its own panel, flush against the sidebar. The panel is the base surface; --bg cards sit darker on it as in the mockup, --surface steps one shade lighter. */
.page.framed {
  --surface: light-dark(#ececee, #27272c);
  margin: 0 8px 8px 0;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-2xl);
  background: light-dark(#f6f6f7, #1f1f23);
}

@media (max-width: 767px) {
  .page.framed {
    margin: 0;
    border: none;
    border-radius: 0;
  }
  .shell {
    flex-direction: column-reverse;
  }
}
</style>

<style>
/* Unscoped: the card lives inside the routed view. Only the form content fades; the card box persists and resizes. */
.auth-leave-active .card .fold { transition: opacity 0.15s ease-in; }
.auth-leave-to .card .fold { opacity: 0; }
.auth-enter-active .card .fold { transition: opacity 0.25s ease-out 0.1s; }
.auth-enter-from .card .fold { opacity: 0; }
</style>
