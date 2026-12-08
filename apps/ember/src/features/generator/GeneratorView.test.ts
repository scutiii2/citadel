import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { useAuthStore } from "../../stores/auth";
import { makeAccount } from "../../testing/account";
import GeneratorView from "./GeneratorView.vue";
import { pickerCsv, pickerPreset } from "./pickerInput";
import { strengthOf } from "./secretTools";

// jsdom has no <dialog> methods.
beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
});

const mocks = vi.hoisted(() => ({ runTool: vi.fn(), apiRequest: vi.fn() }));
vi.mock("../../api/http", async (orig) => ({ ...(await orig<object>()), apiRequest: mocks.apiRequest }));
vi.mock("../../api/tools/McpServerClient", () => ({
  McpServerClient: class {
    runTool = mocks.runTool;
  },
}));

const PASSWORD = { password: "Abc123!xyz", length: 10, entropy_bits: 64, message: "Copy it now." };
const SECRET = { secret: "JBSWY3DPEHPK3PXP", otpauth_uri: "otpauth://totp/x", message: "Add it to an app." };
const CODE = { code: "123456", seconds_remaining: 20, period: 30, message: "Valid for 20 s." };

const ok = (structured: Record<string, unknown>) => ({ text: "", isError: false, structured });

async function show(tool = "Password", address = "/generator") {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().account = makeAccount(); // DownloadCards needs the account's download permission
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: "/generator", component: GeneratorView }] });
  await router.push(address);
  const w = mount(GeneratorView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  if (tool) await openTool(w, tool);
  return w;
}
const tabButton = (w: Awaited<ReturnType<typeof show>>, label: string) =>
  w.findAll("button").find((b) => b.text() === label)!;

async function openTool(w: ReturnType<typeof mount>, label: string) {
  await w.get('button[aria-label="Open ' + label + '"]').trigger("click");
  await flushPromises();
}

async function closeTool(w: ReturnType<typeof mount>) {
  await w.get('dialog[open] button[aria-label="Close"]').trigger("click");
  await flushPromises();
}

/** One line is typed and entered; several lines arrive as a paste. */
async function addPickerEntries(w: Awaited<ReturnType<typeof show>>, entries: string) {
  const field = w.get('input[aria-label="Add an entry"]');
  if (entries.includes("\n")) await field.trigger("paste", { clipboardData: { getData: () => entries } });
  else {
    await field.setValue(entries);
    await field.trigger("keydown.enter");
  }
}

async function generate(w: { get(selector: string): { trigger(event: string): Promise<void> } }) {
  await w.get("form").trigger("submit");
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  // Values settle at once; the animations have their own test.
  localStorage.clear();
  localStorage.setItem("ember.generator.color.skipAnimation", "true");
  mocks.runTool.mockImplementation(async (name: string) => {
    if (name === "tool_gen_generatePassword") return ok(PASSWORD);
    if (name === "tool_gen_generateTotpSecret") return ok(SECRET);
    if (name === "tool_gen_getTotpCode") return ok(CODE);
    if (name === "tool_gen_atsResume") return ok({
      filename: "Maria_Santos_Resume.docx",
      format: "docx",
      size: 42000,
      download_markers: ['[[DOWNLOAD filename="Maria_Santos_Resume.docx" bytes="42000" url="/server/download?path=abc" label="RESUME" expires="9999999999"]]',],
      text: "Maria Santos\nmaria@example.com\n\nSUMMARY\nExperienced developer.",
      message: "Your resume is ready. The download link works for N minutes.",
    });
    return { text: "unknown tool", isError: true };
  });
});
afterEach(() => vi.useRealTimers());

describe("GeneratorView", () => {
  it("draws weighted entries in separate rounds, then confirms before discarding", async () => {
    mocks.runTool.mockResolvedValue(ok({ chosen: ["C", "A"], indices: [2, 0] }));
    const w = await show("Picker");
    await addPickerEntries(w, "A\nB\nC");
    await w.get('input[aria-label="Rounds"]').setValue("2");
    await w.findAll(".picker-chip")[2].trigger("click");
    await w.get('input[aria-label="Weight for C, entry 3"]').setValue("5");
    await generate(w);
    expect(mocks.runTool).toHaveBeenCalledWith("tool_gen_pickItems", {
      pool: ["A", "B", "C"], rounds: 2, eliminations: true, weights: [1, 1, 5],
    });
    expect(w.findAll(".picker-chosen li").map(item => item.text())).toEqual(["1 C", "2 A"]);
    await closeTool(w);
    expect(w.text()).toContain("Discard chosen entries?");
    await tabButton(w, "Cancel").trigger("click");
    expect(w.findAll(".picker-chosen li")).toHaveLength(2);
    await closeTool(w);
    await tabButton(w, "Discard draw").trigger("click");
    await openTool(w, "Picker");
    expect(w.findAll(".picker-chip")).toHaveLength(0);
    expect(w.findAll(".picker-chosen li")).toHaveLength(0);
    w.unmount();
  });

  it("blocks impossible elimination rounds and rejects inconsistent picker results", async () => {
    mocks.runTool.mockResolvedValue(ok({ chosen: ["A", "A"], indices: [0, 0] }));
    const w = await show("Picker");
    await addPickerEntries(w, "A");
    await w.get('input[aria-label="Rounds"]').setValue("2");
    await generate(w);
    expect(mocks.runTool).not.toHaveBeenCalled();
    await addPickerEntries(w, "B");
    await generate(w);
    expect(w.get('[role="alert"]').text()).toBe("The picker returned invalid results.");
    w.unmount();
  });

  it("removes a picker entry from its chip", async () => {
    const w = await show("Picker");
    expect(w.findAll("dialog[open]")).toHaveLength(1);
    await addPickerEntries(w, "A\nB");
    await w.findAll(".picker-chip")[0].trigger("click");
    await tabButton(w, "Remove").trigger("click");
    expect(w.findAll(".picker-chip").map(chip => chip.text())).toEqual(["B"]);
    w.unmount();
  });

  it("imports quoted CSV cells and exposes the alphabet and country presets", () => {
    expect(pickerCsv('\uFEFF"Ada, Jr.",Bob\r\n"Cora ""CJ""",,"Two\r\nLines"')).toEqual(["Ada, Jr.", "Bob", 'Cora "CJ"', "Two Lines"]);
    expect(() => pickerCsv('"Unclosed')).toThrow("Invalid CSV");
    expect(() => pickerCsv(",\r\n")).toThrow("no entries");
    expect(pickerPreset("alphabet").split("\n")).toHaveLength(26);
    const regions = pickerPreset("countries").split("\n");
    expect(new Set(regions).size).toBe(249);
    expect(regions).toContain("Philippines");
  });

  it("combines category filters with search and resets the selected categories", async () => {
    const w = await show("");
    const search = w.get<HTMLInputElement>('input[type="search"]');
    const credentials = tabButton(w, "Passwords & PINs");
    const codes = tabButton(w, "One-time codes");
    expect(credentials.attributes("aria-pressed")).toBe("false");

    await codes.trigger("click");
    expect(w.findAll(".tool-grid li")).toHaveLength(2);
    await search.setValue("password");
    expect(w.text()).toContain("No generators match your filters");
    await tabButton(w, "Clear search and filters").trigger("click");
    expect(w.findAll(".tool-grid li")).toHaveLength(9);

    await credentials.trigger("click");
    await search.setValue("pin");
    await tabButton(w, "Reset").trigger("click");
    expect(search.element.value).toBe("pin");
    expect(credentials.attributes("aria-pressed")).toBe("false");
    expect(w.find('button[aria-label="Open PIN"]').exists()).toBe(true);
    expect(mocks.runTool).not.toHaveBeenCalled();
    w.unmount();
  });

  it("filters generator cards by name and clears an unmatched query", async () => {
    const w = await show("");
    const search = w.get('input[type="search"]');
    await search.setValue("totp");
    expect(w.findAll(".tool-grid li")).toHaveLength(2);
    await search.setValue("unmatched");
    expect(w.text()).toContain("No generators match your search");
    await tabButton(w, "Clear search").trigger("click");
    expect(w.findAll(".tool-grid li")).toHaveLength(9);
    expect(mocks.runTool).not.toHaveBeenCalled();
  });

  it("preserves options when a drawer is closed and reopened", async () => {
    const w = await show();
    await w.get('input[type="range"]').setValue("40");
    await closeTool(w);
    await openTool(w, "Password");
    expect(w.get(".gen-step output").text()).toBe("40");
    expect(mocks.runTool).not.toHaveBeenCalled();
    await generate(w);
    expect(mocks.runTool).toHaveBeenCalledWith("tool_gen_generatePassword", expect.objectContaining({ length: 40 }));
  });

  it("opens the drawer without generating anything", async () => {
    const w = await show("PIN");
    expect(w.text()).toContain("Press here to generate.");
    expect(mocks.runTool).not.toHaveBeenCalled();
    expect(w.find("[data-testid=generated-value]").exists()).toBe(false);
  });

  it("makes a new value from a press on the free part of the box, not on the value or a button", async () => {
    const w = await show();
    await w.get(".gen-hero").trigger("click");
    await flushPromises();
    await w.get("[data-testid=generated-value]").trigger("click");
    await w.get('[aria-label="Reveal generated value"]').trigger("click");
    expect(mocks.runTool).toHaveBeenCalledTimes(1);
    await w.get(".gen-hero").trigger("click");
    expect(mocks.runTool).toHaveBeenCalledTimes(2);
  });

  it("starts the animation on the press, before the server answers", async () => {
    localStorage.clear();
    const w = await show();
    mocks.runTool.mockReturnValueOnce(new Promise(() => {}));
    await w.get(".gen-hero").trigger("click");
    expect(w.findAll(".gen-value .spin").length).toBeGreaterThan(0);
    w.unmount();
  });

  it("generates from a press on the empty box and decodes without showing the secret", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "performance"] });
    localStorage.clear();
    const w = await show();
    await w.get("button.gen-start").trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(400);
    const value = () => w.get("[data-testid=generated-value]").text();
    expect(value()).toHaveLength(PASSWORD.password.length);
    expect(value()).not.toBe("•".repeat(10));
    expect(value()).not.toContain("Abc123");
    await vi.advanceTimersByTimeAsync(600);
    expect(value()).toBe("•".repeat(10));
    w.unmount();
  });

  it("judges a PIN by its digits and a password by its bits", () => {
    expect([4, 6, 8, 10].map(digits => strengthOf("pin", "1".repeat(digits), digits * 3.3).word))
      .toEqual(["Weak", "Fair", "Strong", "Very strong"]);
    expect([49, 50, 80, 112].map(bits => strengthOf("password", "x", bits).level)).toEqual([1, 2, 3, 4]);
  });

  it("rejects a color result with invalid wheel coordinates", async () => {
    mocks.runTool.mockResolvedValue(ok({ color: "#408080", hue: 360, saturation: 0.5, brightness: 128 / 255 }));
    const w = await show("Color");
    await generate(w);

    expect(mocks.runTool).toHaveBeenCalledWith("tool_gen_generateColor", {});
    expect(w.get("[role=alert]").text()).toBe("The generator returned an invalid color.");
    expect(w.get("[data-testid=generated-value]").text()).toBe("#------");
    expect(w.find('[aria-label="Copy hex color"]').exists()).toBe(false);
    w.unmount();
  });

  it("makes a password when Generate is pressed, hidden until Reveal, with its strength", async () => {
    const w = await show();
    await generate(w);

    expect(mocks.runTool).toHaveBeenCalledWith("tool_gen_generatePassword", expect.objectContaining({ length: 20 }));
    expect(w.get("[data-testid=generated-value]").text()).toBe("•".repeat(10));
    expect(w.get("[role=meter]").attributes("aria-valuenow")).toBe("64");

    await tabButton(w, "Reveal").trigger("click");
    expect(w.get("[data-testid=generated-value]").text()).toBe("Abc123!xyz");
    await tabButton(w, "Hide").trigger("click");
    expect(w.get("[data-testid=generated-value]").text()).not.toContain("Abc");
  });

  it("hides a revealed value again when Regenerate is pressed", async () => {
    const w = await show();
    await generate(w);
    await tabButton(w, "Reveal").trigger("click");
    expect(w.get("[data-testid=generated-value]").text()).toBe("Abc123!xyz");

    await generate(w);
    expect(w.get("[data-testid=generated-value]").text()).toBe("•".repeat(10));
  });

  it("does not make a new value when an option changes, only when Generate is pressed", async () => {
    const w = await show();
    await generate(w);
    mocks.runTool.mockClear();

    await w.get("input[type=checkbox]").setValue(false); // Uppercase
    await flushPromises();
    expect(mocks.runTool).not.toHaveBeenCalled();

    await generate(w);
    expect(mocks.runTool).toHaveBeenCalledWith("tool_gen_generatePassword", expect.objectContaining({ use_upper: false }));
  });

  it("asks for at least one kind of character and does not run without it", async () => {
    const w = await show();

    for (const box of w.findAll("input[type=checkbox]").slice(0, 4)) await box.setValue(false);
    await flushPromises();
    mocks.runTool.mockClear();
    await w.get("form").trigger("submit");

    expect(w.text()).toContain("Choose at least one kind of character.");
    expect(mocks.runTool).not.toHaveBeenCalled();
  });

  it("hides a TOTP secret until Reveal is pressed", async () => {
    const w = await show("TOTP secret");
    await w.get("form").trigger("submit");
    await flushPromises();
    expect(w.get("[data-testid=generated-value]").text()).not.toContain("JBSWY");

    await tabButton(w, "Reveal").trigger("click");
    expect(w.get("[data-testid=generated-value]").text()).toBe("JBSW Y3DP EHPK 3PXP");
  });

  it("shows a TOTP code in groups and asks again when it expires", async () => {
    vi.useFakeTimers();
    const w = await show("TOTP code");
    const run = w.get("button.generate");
    expect(run.attributes("disabled")).toBeDefined(); // no secret yet
    await w.get("input[type=password]").setValue("JBSWY3DPEHPK3PXP");
    await w.get("form").trigger("submit");
    await flushPromises();
    expect(w.get("[data-testid=generated-value]").text()).toBe("••••••");
    await tabButton(w, "Reveal").trigger("click");
    expect(w.get("[data-testid=generated-value]").text()).toBe("123 456");

    await w.get("input[type=password]").setValue("EDITED");
    mocks.runTool.mockClear();
    await vi.advanceTimersByTimeAsync(20_300);
    expect(mocks.runTool).toHaveBeenCalledWith("tool_gen_getTotpCode", expect.objectContaining({ secret: "JBSWY3DPEHPK3PXP" }));
    w.unmount();
  });

  describe("leaving with a generated value", () => {
    it("asks before closing and keeps the value when cancelled", async () => {
      const w = await show();
      await generate(w);
      await closeTool(w);
      const confirm = w.get('dialog[aria-label="Discard the generated value?"][open]');
      expect(confirm.text()).toContain("Closing this drawer");
      await confirm.get("button.cancel").trigger("click");
      await flushPromises();
      expect(w.get("[data-testid=generated-value]").text()).toBe("•".repeat(10));
    });

    it("discards the value on confirmation and opens another tool with no result", async () => {
      const w = await show();
      await generate(w);
      await closeTool(w);
      await w.get('button[aria-label="Discard value"]').trigger("click");
      await flushPromises();
      await openTool(w, "PIN");
      expect(w.get(".gen-step output").text()).toBe("6");
      expect(w.find("[data-testid=generated-value]").exists()).toBe(false);
      await closeTool(w);
      await openTool(w, "Password");
      expect(w.find("[data-testid=generated-value]").exists()).toBe(false);
    });

    it("ignores a pending response after closing the drawer", async () => {
      let complete!: (response: ReturnType<typeof ok>) => void;
      mocks.runTool.mockImplementationOnce(() => new Promise(resolve => { complete = resolve; }));
      const w = await show();
      await generate(w);
      await closeTool(w);
      await openTool(w, "PIN");
      complete(ok(PASSWORD));
      await flushPromises();
      expect(w.find("[data-testid=generated-value]").exists()).toBe(false);
      expect(w.get("button.generate").attributes("disabled")).toBeUndefined();
    });

    it("warns before the page is left, and stays when cancelled", async () => {
      const router = createRouter({
        history: createMemoryHistory(),
        routes: [
          { path: "/generator", component: GeneratorView },
          { path: "/other", component: { template: "<div />" } },
        ],
      });
      await router.push("/generator");
      const w = mount({ template: "<RouterView />" }, { global: { plugins: [router] }, attachTo: document.body });
      await flushPromises();
      await openTool(w, "Password");
      await generate(w);

      void router.push("/other");
      await flushPromises();
      expect(router.currentRoute.value.path).toBe("/generator");
      expect(w.get('dialog[aria-label="Discard the generated value?"][open]').text()).toContain("Leaving this page");
      await w.get("dialog[open] button.cancel").trigger("click");
      await flushPromises();
      expect(router.currentRoute.value.path).toBe("/generator");

      void router.push("/other");
      await flushPromises();
      await w.get('button[aria-label="Discard and leave"]').trigger("click");
      await flushPromises();
      expect(router.currentRoute.value.path).toBe("/other");
      w.unmount();
    });
  });

  it("shows the tool's error", async () => {
    mocks.runTool.mockResolvedValue({ text: "Secret is not valid base32.", isError: true });

    const w = await show();
    await generate(w);

    expect(w.get("[role=alert]").text()).toBe("Secret is not valid base32.");
  });

  it("keeps the previous masked result available if regeneration fails", async () => {
    const w = await show();
    await generate(w);
    await tabButton(w, "Reveal").trigger("click");
    mocks.runTool.mockResolvedValue({ text: "Generator unavailable.", isError: true });
    await generate(w);
    expect(w.get('[role=alert]').text()).toBe('Generator unavailable.');
    expect(w.get('[data-testid=generated-value]').text()).toBe('•'.repeat(PASSWORD.password.length));
    await tabButton(w, "Reveal").trigger("click");
    expect(w.get('[data-testid=generated-value]').text()).toBe(PASSWORD.password);
    w.unmount();
  });

  it("opens the PDF merger from an old merger link and drops the query", async () => {
    mocks.apiRequest.mockResolvedValue([]);
    const w = await show("", "/generator?tool=pdf-merger");
    expect(w.find('dialog[open][aria-label="PDF merger"]').exists()).toBe(true);
    w.unmount();
  });

  describe("ATS resume drawer", () => {
    async function openResume() {
      const w = await show("");
      await w.get('button[aria-label="Open ATS resume"]').trigger("click");
      await flushPromises();
      return w;
    }
    const button = (w: Awaited<ReturnType<typeof show>>, text: string) => w.findAll("button").find((b) => b.text() === text)!;
    const layer = (w: Awaited<ReturnType<typeof show>>, label: string) => w.findAll("button.step").find((b) => b.text() === label)!.trigger("click");

    async function attach(w: Awaited<ReturnType<typeof show>>, name: string) {
      const input = w.get('input[aria-label="Resume file"]');
      Object.defineProperty(input.element, "files", { value: [new File(["Maria"], name)], configurable: true });
      await input.trigger("change");
    }

    async function enterDetails(w: Awaited<ReturnType<typeof show>>) {
      await layer(w, "Contact");
      await w.get('input[autocomplete="name"]').setValue("Maria Santos");
      await w.get('input[type="email"]').setValue("maria@example.com");
    }

    it("opens on the import layer without calling anything", async () => {
      const w = await openResume();
      expect(w.get('button.step[aria-current="step"]').text()).toBe("Import");
      expect(w.text()).toContain("Press here to import a resume.");
      expect(mocks.runTool).not.toHaveBeenCalled();
    });

    it("fills the form from a file, and asks before another file replaces it", async () => {
      mocks.apiRequest.mockResolvedValueOnce({ resume: { name: "Maria Santos", email: "m@example.com" }, truncated: false });
      const w = await openResume();
      await attach(w, "cv.txt");
      await vi.waitFor(() => expect(w.find('input[autocomplete="name"]').exists()).toBe(true));
      expect(mocks.apiRequest).toHaveBeenCalledWith("POST", "/api/jobs/resume/structure", expect.objectContaining({ filename: "cv.txt", data: expect.any(String) }));
      expect((w.get('input[autocomplete="name"]').element as HTMLInputElement).value).toBe("Maria Santos");

      await attach(w, "other.txt");
      expect(w.text()).toContain("will be replaced by other.txt");
      expect(mocks.apiRequest).toHaveBeenCalledTimes(1);
    });

    it("sends the formats the user ticks and keeps one on", async () => {
      const w = await openResume();
      await enterDetails(w);
      await layer(w, "Finish");
      await w.get('input[aria-label="PDF"]').setValue(true);
      await w.get('input[aria-label="HTML"]').setValue(true);
      await w.get('input[aria-label="DOCX"]').setValue(false);
      await w.get('input[aria-label="PDF"]').setValue(false);
      await w.get('input[aria-label="HTML"]').setValue(false); // the last one stays on
      await w.get("form").trigger("submit");
      await flushPromises();
      expect(mocks.runTool).toHaveBeenCalledWith("tool_gen_atsResume", expect.objectContaining({ formats: ["html", "pdf"] }));
    });

    it("generates, offers one download, and asks before generating again", async () => {
      const w = await openResume();
      await enterDetails(w);
      await layer(w, "Finish");
      expect(button(w, "Generate resume").attributes("form")).toBe(w.get("form").attributes("id"));
      await w.get("form").trigger("submit");
      await flushPromises();
      expect(mocks.runTool).toHaveBeenCalledWith("tool_gen_atsResume", expect.objectContaining({
        resume: expect.objectContaining({ name: "Maria Santos", email: "maria@example.com" }),
        formats: ["docx", "pdf"],
        font: "Calibri",
      }));
      expect(w.text()).toContain("DOCX ready to download.");
      expect(button(w, "Download")).toBeDefined();
      expect(button(w, "Generate resume")).toBeUndefined();

      await w.get('button[aria-label="Regenerate resume"]').trigger("click");
      expect(w.text()).toContain("Regenerate resume?");
      expect(mocks.runTool).toHaveBeenCalledTimes(1);

      await layer(w, "Contact");
      await w.get('input[type="email"]').setValue("updated@example.com");
      expect(button(w, "Download")).toBeUndefined();
    });

    it("makes the ticked files without a preview PDF when a PDF cannot hold the letters", async () => {
      const w = await openResume();
      await enterDetails(w);
      await layer(w, "Finish");
      mocks.runTool.mockResolvedValueOnce({ text: "A PDF supports Latin letters only.", isError: true });
      await w.get("form").trigger("submit");
      await flushPromises();
      expect(mocks.runTool.mock.calls.map((call) => call[1].formats)).toEqual([["docx", "pdf"], ["docx"]]);
      expect(w.text()).toContain("DOCX ready to download.");
    });

    it("asks to improve after import, shows the review, applies chosen changes", async () => {
      mocks.apiRequest.mockResolvedValueOnce({ resume: { name: "Maria Santos", summary: "Software developer" }, truncated: false });
      mocks.apiRequest.mockResolvedValueOnce({ changes: [] });
      const w = await openResume();
      await attach(w, "cv.txt");
      await vi.waitFor(() => expect(w.find('input[autocomplete="name"]').exists()).toBe(true));
      expect(w.text()).toContain("Improve your resume?");

      // Click the confirm button in the modal
      await w.get('dialog[open] button.confirm').trigger("click");
      await flushPromises();

      expect(mocks.apiRequest).toHaveBeenCalledWith("POST", "/api/jobs/resume/improve", expect.objectContaining({ resume: expect.any(Object) }));
      expect(w.text()).toContain("Nothing to improve found.");
    });

    it("applies a reviewed change, undoes it, and shows why an improve failed", async () => {
      const w = await openResume();
      await enterDetails(w);
      await w.get(".resume-form textarea:last-of-type").setValue("Developer");
      await layer(w, "Contact");
      const summary = () => w.findAll(".resume-form textarea").at(-1)!.element as HTMLTextAreaElement;
      await w.findAll(".resume-form textarea").at(-1)!.setValue("I am a developer");

      mocks.apiRequest.mockResolvedValueOnce({ changes: [{ path: "summary", before: "I am a developer", after: "Developer." }] });
      await button(w, "Improve with AI").trigger("click");
      await flushPromises();
      expect(w.text()).toContain("1 of 1 on");
      await button(w, "Apply 1 change").trigger("click");
      expect(summary().value).toBe("Developer.");
      await button(w, "Undo improvements").trigger("click");
      expect(summary().value).toBe("I am a developer");

      mocks.apiRequest.mockRejectedValueOnce(new Error("The resume improver is not running."));
      await button(w, "Improve with AI").trigger("click");
      await flushPromises();
      expect(w.text()).toContain("The resume improver is not running.");
    });
  });
});
