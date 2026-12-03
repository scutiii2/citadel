import { createApp } from "vue";
import { createPinia } from "pinia";
import "./style.css";
import App from "./App.vue";
import { FULLSCREEN_DRAWERS_KEY, initTheme, installFileDropGuard } from "@citadel/ui";
import { router } from "./router";

initTheme("ember_web.theme");
installFileDropGuard();
createApp(App).provide(FULLSCREEN_DRAWERS_KEY, true).use(createPinia()).use(router).mount("#app");
