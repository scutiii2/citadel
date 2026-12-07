import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { commandsClient } from "../../api/tools/CommandsClient";
import { agentsClient } from "../agents/api/AgentsClient";
import { ticketsClient } from "../tickets/api/TicketsClient";
import { usageClient } from "../usage/api/UsageClient";
import { createMemoryHistory, createRouter } from "vue-router";
import type { Account } from "../../api/auth/AuthClient";
import { NAV_PAGES } from "../../router/pages";
import { useAuthStore } from "../../stores/auth";
import { useChatStore } from "../chat/stores/chat";
import OverviewView from "./OverviewView.vue";

function setup(permissions: string[], emailVerified = true) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  const account: Account = {
    id: 1, username: "ada", email: "ada@example.com", email_verified: emailVerified,
    roles: [], permissions,
  };
  auth.account = account;
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [...NAV_PAGES.map((p) => ({ path: p.to, component: { template: "<div />" } })),
      { path: "/account", component: { template: "<div />" } }],
  });
  const wrapper = mount(OverviewView, { global: { plugins: [pinia, router] } });
  return { wrapper, auth, router };
}

const hrefs = (wrapper: ReturnType<typeof setup>["wrapper"]) => wrapper.findAll(".jump-link").map((link) => link.attributes("href"));

beforeEach(() => {
  vi.spyOn(ticketsClient, "unreadCount").mockResolvedValue(2);
  vi.spyOn(agentsClient, "list").mockResolvedValue([{ status: "running" }, { status: "offline" }] as never);
  vi.spyOn(commandsClient, "capabilities").mockResolvedValue([{ enabled: true }, { enabled: false }, { enabled: true }] as never);
  vi.spyOn(usageClient, "mine").mockResolvedValue({ report: { total_tokens: 1234 }, six_hour: { used: 1, limit: 10 }, weekly: { used: 0, limit: 0 } } as never);
});

describe("OverviewView", () => {
  it("shows live counts only for permitted pages, and Unavailable when a count fails", async () => {
    vi.spyOn(agentsClient, "list").mockRejectedValue(new Error("down"));
    const { wrapper } = setup(["chat.use"]);
    await flushPromises();
    const tiles = wrapper.findAll(".tile").map((t) => t.text());
    expect(tiles).toEqual([
      expect.stringContaining("Agents running"), expect.stringContaining("Capabilities on"), expect.stringContaining("Tokens, last 7 days"),
    ]);
    expect(tiles[0]).toContain("Unavailable");
    expect(tiles[1]).toContain("2");
    expect(tiles[2]).toContain("1,234");
  });

  it("only offers permitted pages, with real links and an account shortcut", async () => {
    const { wrapper, router } = setup(["chat.use", "tools.execute", "files.upload", "files.download", "chat.share", "extensions.personal.manage", "watchers.view"]);
    expect(wrapper.find(".ask").exists()).toBe(true);
    expect(hrefs(wrapper)).toEqual(expect.arrayContaining(["/agents", "/capabilities", "/brain", "/shares", "/global", "/generator", "/usage", "/settings", "/account"]));
    expect(hrefs(wrapper)).not.toContain("/tickets");
    expect(wrapper.text()).toContain("ada");
    await wrapper.find('.jump-link[href="/capabilities"]').trigger("click");
    await router.isReady();
    expect(router.currentRoute.value.path).toBe("/capabilities");
  });

  it("hides chat without permissions, while keeping Account", async () => {
    const { wrapper, auth } = setup([]);
    expect(wrapper.find(".ask").exists()).toBe(false);
    expect(hrefs(wrapper)).toEqual(["/account"]);
    auth.account = { ...auth.account!, permissions: ["traffic.view", "roles.manage"] };
    await wrapper.vm.$nextTick();
    expect(hrefs(wrapper)).toEqual(["/account", "http://localhost:26501/overview"]);
    expect(wrapper.get(".admin-shortcut").attributes("target")).toBe("_blank");
    expect(wrapper.get(".admin-shortcut").attributes("rel")).toBe("noopener noreferrer");
  });

  it("sends the question in a new chat and moves to the chat page", async () => {
    const { wrapper, router } = setup(["chat.use"]);
    const chat = useChatStore();
    chat.listReady = true;
    const send = vi.spyOn(chat, "send").mockResolvedValue(true);
    await router.push("/account");
    await wrapper.get(".ask input").setValue("  hello  ");
    await wrapper.get(".ask").trigger("submit");
    await flushPromises();
    expect(send).toHaveBeenCalledWith("hello");
    expect(router.currentRoute.value.path).toBe("/");
  });

  it("does not offer permission-gated actions to unverified accounts", () => {
    const { wrapper } = setup(["chat.use", "tools.view", "traffic.view", "roles.manage", "tools.execute", "files.upload", "files.download", "chat.share", "extensions.personal.manage"], false);
    expect(wrapper.find(".ask").exists()).toBe(false);
    expect(hrefs(wrapper)).toEqual(["/account"]);
  });
});

describe("pages hidden by the administrator", () => {
  it("leaves them out of the links", async () => {
    const { wrapper } = setup(["chat.use"]);
    const { usePageVisibilityStore } = await import("../../stores/navigation/pageVisibility");
    usePageVisibilityStore().hidden = ["/usage"];
    await wrapper.vm.$nextTick();

    expect(wrapper.find('.jump-link[href="/usage"]').exists()).toBe(false);
    expect(hrefs(wrapper)).toContain("/agents");
  });
});
