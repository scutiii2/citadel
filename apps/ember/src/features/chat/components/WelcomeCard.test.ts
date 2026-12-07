import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { STARTERS } from "../utils/welcome";
import WelcomeCard from "./WelcomeCard.vue";

describe("WelcomeCard", () => {
  it("greets the person and offers the starters", async () => {
    const w = mount(WelcomeCard, { props: { name: "lex" } });

    expect(w.get("h2").text()).toMatch(/^Good (morning|afternoon|evening), lex$/);
    expect(w.findAll(".start")).toHaveLength(STARTERS.length);
    await w.findAll(".start")[0]!.trigger("click");
    expect(w.emitted("starter")).toEqual([[STARTERS[0]!.prompt]]);
  });

  it("offers saved prompts and recent chats only when there are some", async () => {
    const empty = mount(WelcomeCard);
    expect(empty.find(".saved").exists()).toBe(false);
    expect(empty.find(".recent").exists()).toBe(false);

    const w = mount(WelcomeCard, { props: {
      prompts: [{ id: "p1", name: "explain", body: "Explain this." }],
      recent: [{ id: "c1", title: "Resume rewrite", updatedAt: Date.now() }],
    } });
    await w.get(".chip").trigger("click");
    await w.get(".again").trigger("click");

    expect(w.emitted("starter")).toEqual([["Explain this."]]);
    expect(w.emitted("open")).toEqual([["c1"]]);
  });
});
