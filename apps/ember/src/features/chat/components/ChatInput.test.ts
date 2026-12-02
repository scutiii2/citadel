import { useAuthStore } from "../../../stores/auth";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { attachmentsClient, type AttachmentFile } from "../../../api/files/AttachmentsClient";
import type { PromptTemplate } from "../api/TemplatesClient";
import { withAttachments } from "../../../utils/content/attachments";
import ChatInput from "./ChatInput.vue";
import inputSource from "./ChatInput.vue?raw";
import menuSource from "./ChatSettingsMenu.vue?raw";
import { useToolConnectionsStore } from "../../../stores/toolConnections";

vi.mock("../../../api/files/AttachmentsClient", () => ({ attachmentsClient: { file: vi.fn(), document: vi.fn(), dictate: vi.fn() } }));

const dictationHooks = vi.hoisted(() => ({ current: undefined as undefined | { onPartial?: (text: string) => void } }));
vi.mock("../composables/useDictation", async (original) => {
  const actual = await original<typeof import("../composables/useDictation")>();
  return { ...actual, useDictation: (...args: Parameters<typeof actual.useDictation>) => {
    dictationHooks.current = args[2];
    return actual.useDictation(...args);
  } };
});

const upload = vi.mocked(attachmentsClient.file);
const readDocument = vi.mocked(attachmentsClient.document);

const uploaded = (over: Partial<AttachmentFile> = {}): AttachmentFile => ({
  filename: "scan.pdf", file_id: "file-1", kind: "pdf", size: 1, pages: 2, expires_at: 2000000000,
  text: "", char_count: 0, truncated: false, table: null, read: null, ...over,
});
const SHEET = { table_id: "tbl-1", filename: "sales.csv", rows: 1200, columns: ["region", "units"], sheet: null, notes: [] };

function mountInput(props: Record<string, unknown> = {}) {
  return mount(ChatInput, { props: { busy: false, ...props }, attachTo: document.body });
}

const file = (name = "shot.png") => new File(["x"], name);

/** A clipboard as the paste event sees it. */
const clipboard = (files: File[], plain = "") => ({ files, getData: (type: string) => (type === "text/plain" ? plain : "") });

/** A drag as the drag events see it. */
const drag = (types: string[], files: File[] = []) => ({ types, files });

beforeEach(() => {
  setActivePinia(createPinia());
  useAuthStore().account = { id: 1, username: "admin", email: "a@example.com", email_verified: true, roles: [], permissions: ["files.upload"] };
  upload.mockReset();
  readDocument.mockReset();
  upload.mockImplementation(async (f: File) => uploaded({ filename: f.name }));
});

afterEach(() => {
  document.body.innerHTML = "";
});

describe("compact composer tools", () => {
  it("opens extra tools and closes them after asking a structured question", async () => {
    const wrapper = mountInput();
    const trigger = wrapper.get('button[aria-label="More message tools"]');
    expect(trigger.attributes("aria-expanded")).toBe("false");
    await trigger.trigger("click");
    expect(trigger.attributes("aria-expanded")).toBe("true");
    await wrapper.get('button[aria-label="Ask a multiple choice or yes or no question"]').trigger("click");
    expect(wrapper.emitted("triage")).toHaveLength(1);
    expect(trigger.attributes("aria-expanded")).toBe("false");
    wrapper.unmount();
  });

  it("dismisses extra tools on an outside press", async () => {
    const wrapper = mountInput();
    const trigger = wrapper.get('button[aria-label="More message tools"]');
    await trigger.trigger("click");
    document.body.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    await wrapper.vm.$nextTick();
    expect(trigger.attributes("aria-expanded")).toBe("false");
    wrapper.unmount();
  });
});

describe("dictation feedback", () => {
  const close = vi.fn().mockResolvedValue(undefined);
  const stopTrack = vi.fn();
  beforeEach(() => {
    vi.useFakeTimers();
    close.mockClear();
    stopTrack.mockClear();
    vi.stubGlobal("AudioContext", class {
      state = "running";
      close = close;
      createMediaStreamSource = () => ({ connect() {}, disconnect() {} });
      createAnalyser = () => ({ fftSize: 0, disconnect() {}, getByteTimeDomainData: (data: Uint8Array) => data.fill(160) });
    });
    vi.stubGlobal("MediaRecorder", class {
      static isTypeSupported = () => true;
      state = "inactive";
      onstop?: () => void;
      ondataavailable?: (event: { data: Blob }) => void;
      requestData() { this.ondataavailable?.({ data: new Blob(["recording"]) }); }
      start() { this.state = "recording"; }
      stop() { this.state = "inactive"; this.onstop?.(); }
    });
    Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: {
      getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: stopTrack }] }),
    } });
    vi.mocked(attachmentsClient.dictate).mockImplementation(() => new Promise(() => {}));
  });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("locks the snapshot before microphone permission, replaces partials and restores on cancel", async () => {
    let grant!: (stream: MediaStream) => void;
    vi.mocked(navigator.mediaDevices.getUserMedia).mockReturnValue(new Promise((resolve) => { grant = resolve; }));
    const wrapper = mountInput({ suggestion: "Suggested change", history: ["Old question"] });
    const input = wrapper.get("textarea");
    await input.setValue("Original draft");
    await wrapper.get("button.dictation").trigger("click");
    expect(input.attributes("readonly")).toBeDefined();
    expect(input.attributes("aria-readonly")).toBe("true");
    expect(wrapper.get(".locked-hint").text()).toContain("Draft locked");
    await input.trigger("keydown", { key: "Enter" });
    (wrapper.vm as unknown as { insertText: (text: string) => void }).insertText("Saved prompt");
    expect(wrapper.emitted("send")).toBeUndefined();
    expect((input.element as HTMLTextAreaElement).value).toBe("Original draft");
    grant({ getTracks: () => [{ stop: stopTrack }] } as unknown as MediaStream);
    await flushPromises();
    dictationHooks.current?.onPartial?.("First hypothesis");
    await wrapper.vm.$nextTick();
    expect((input.element as HTMLTextAreaElement).value).toBe("Original draft\nFirst hypothesis");
    dictationHooks.current?.onPartial?.("Corrected hypothesis");
    await wrapper.vm.$nextTick();
    expect((input.element as HTMLTextAreaElement).value).toBe("Original draft\nCorrected hypothesis");
    await wrapper.get('button[aria-label="Cancel dictation"]').trigger("click");
    expect((input.element as HTMLTextAreaElement).value).toBe("Original draft");
    expect(input.attributes("readonly")).toBeUndefined();
    wrapper.unmount();
  });

  it("blocks suggestion, history and programmatic draft edits while locked", async () => {
    const wrapper = mountInput({ suggestion: "Predicted question", history: ["Previous question"] });
    const input = wrapper.get("textarea");
    await wrapper.get("button.dictation").trigger("click");
    await input.trigger("keydown", { key: "Tab" });
    await input.trigger("keydown", { key: "ArrowUp" });
    (wrapper.vm as unknown as { setDraft: (text: string) => void }).setDraft("Command form changed the draft");
    await wrapper.vm.$nextTick();
    expect((input.element as HTMLTextAreaElement).value).toBe("");
    expect(wrapper.emitted("suggestionUsed")).toBeUndefined();
    await input.trigger("keydown", { key: "Escape" });
    expect(input.attributes("readonly")).toBeUndefined();
    await input.trigger("keydown", { key: "Tab" });
    expect((input.element as HTMLTextAreaElement).value).toBe("Predicted question");
    wrapper.unmount();
  });

  it("preserves the exact base whitespace in partial and final text", async () => {
    const wrapper = mountInput();
    const input = wrapper.get("textarea");
    const base = "Original draft  \n";
    await input.setValue(base);
    await wrapper.get("button.dictation").trigger("click");
    dictationHooks.current?.onPartial?.("Live words");
    await wrapper.vm.$nextTick();
    expect((input.element as HTMLTextAreaElement).value).toBe(`${base}\nLive words`);
    dictationHooks.current?.onPartial?.("");
    await wrapper.vm.$nextTick();
    expect((input.element as HTMLTextAreaElement).value).toBe(base);
    vi.mocked(attachmentsClient.dictate).mockResolvedValue({ text: "Final words" } as never);
    await wrapper.get("button.dictation").trigger("click");
    await flushPromises();
    expect((input.element as HTMLTextAreaElement).value).toBe(`${base}\nFinal words`);
    expect(input.attributes("readonly")).toBeUndefined();
    wrapper.unmount();
  });

  it("keeps list drafts visible and unlocks a final transcript without sending", async () => {
    const wrapper = mountInput();
    (wrapper.vm as unknown as { setDraft: (text: string) => void }).setDraft("- Keep this list");
    await flushPromises();
    await wrapper.get("button.dictation").trigger("click");
    const input = wrapper.get("textarea");
    expect((input.element as HTMLTextAreaElement).value).toBe("- Keep this list");
    dictationHooks.current?.onPartial?.("Live words");
    vi.mocked(attachmentsClient.dictate).mockResolvedValue({ text: "Final words" } as never);
    await wrapper.get("button.dictation").trigger("click");
    await flushPromises();
    expect(wrapper.text()).not.toContain("Draft locked");
    expect(wrapper.emitted("send")).toBeUndefined();
    expect(wrapper.find("textarea").exists() ? (wrapper.get("textarea").element as HTMLTextAreaElement).value : wrapper.get(".list-composer").text()).toContain("Final words");
    wrapper.unmount();
  });

  it("keeps the stop button mounted with a live waveform, timer and a quiet status announcement", async () => {
    const wrapper = mountInput();
    const button = wrapper.get("button.dictation");
    const element = button.element;
    await button.trigger("click");
    await vi.advanceTimersByTimeAsync(1100);
    expect(wrapper.get("button.dictation").element).toBe(element);
    expect(button.attributes("aria-label")).toBe("Stop dictation");
    expect(button.attributes("aria-pressed")).toBe("true");
    expect(wrapper.findAll(".dictation-waveform span")).toHaveLength(24);
    expect(wrapper.get(".dictation-timer").text()).toBe("0:01 / 2:30");
    expect(wrapper.get(".dictation-status").text()).toContain("Recording");
    expect(wrapper.get(".dictation-status").text()).toContain("periodic");
    expect(wrapper.get(".locked-hint").text()).toContain("periodic");
    expect(wrapper.get("[data-testid=live-mode]").text()).toBe("Updating every few seconds");
    vi.spyOn(performance, "now").mockReturnValue(performance.now() + 139000);
    await vi.advanceTimersByTimeAsync(100);
    expect(button.classes()).toContain("ending");
    expect(wrapper.get(".dictation-timer").text()).toBe("2:20 / 2:30");
    await button.trigger("click");
    expect(close).toHaveBeenCalledTimes(1);
    expect(button.attributes("disabled")).toBeDefined();
    expect(button.attributes("aria-busy")).toBe("true");
    expect(button.text()).toContain("Transcribing…");
    expect(wrapper.get("textarea").attributes("readonly")).toBeDefined();
    expect(wrapper.get(".dictation-status").text()).toContain("Recording stopped");
    wrapper.unmount();
  });

  it.each(["conversation", "account", "unmount"])("releases recording when the %s changes", async (change) => {
    const wrapper = mountInput({ conversationId: "first" });
    await wrapper.get("textarea").setValue("Scoped draft");
    await wrapper.get("button.dictation").trigger("click");
    dictationHooks.current?.onPartial?.("Private partial");
    await wrapper.vm.$nextTick();
    if (change === "conversation") await wrapper.setProps({ conversationId: "second" });
    if (change === "account") { useAuthStore().account = null; await wrapper.vm.$nextTick(); }
    if (change === "unmount") wrapper.unmount();
    expect(close).toHaveBeenCalledTimes(1);
    expect(stopTrack).toHaveBeenCalledTimes(1);
    if (change !== "unmount") {
      expect((wrapper.get("textarea").element as HTMLTextAreaElement).value).toBe("Scoped draft");
      expect(wrapper.get("textarea").attributes("readonly")).toBeUndefined();
      wrapper.unmount();
    }
  });

  it("restores the original draft and unlocks when final transcription fails", async () => {
    const wrapper = mountInput();
    await wrapper.get("textarea").setValue("Keep my text");
    await wrapper.get("button.dictation").trigger("click");
    dictationHooks.current?.onPartial?.("Discard these live words");
    vi.mocked(attachmentsClient.dictate).mockRejectedValue(new Error("Speech unavailable"));
    await wrapper.get("button.dictation").trigger("click");
    await flushPromises();
    expect((wrapper.get("textarea").element as HTMLTextAreaElement).value).toBe("Keep my text");
    expect(wrapper.get("textarea").attributes("readonly")).toBeUndefined();
    expect(wrapper.get('[role="alert"]').text()).toBe("Speech unavailable");
    expect(wrapper.emitted("send")).toBeUndefined();
    wrapper.unmount();
  });

  it("releases recording when a cached composer is deactivated", async () => {
    const wrapper = mount({
      components: { ChatInput },
      data: () => ({ show: true }),
      template: '<KeepAlive><ChatInput v-if="show" :busy="false" /></KeepAlive>',
    });
    await wrapper.get("button.dictation").trigger("click");
    await wrapper.setData({ show: false });
    expect(close).toHaveBeenCalledTimes(1);
    expect(stopTrack).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });
});

describe("giving back a question that was not taken", () => {
  it("puts the typed text and its files back into an empty box", async () => {
    const wrapper = mountInput();
    const question = withAttachments("Summarise this", [{ filename: "notes.txt", chars: 5, truncated: false, text: "hello" }]);

    (wrapper.vm as unknown as { restore: (q: string) => void }).restore(question);
    await flushPromises();

    expect((wrapper.find("textarea").element as HTMLTextAreaElement).value).toBe("Summarise this");
    expect(wrapper.find(".attachments li").text()).toContain("notes.txt");
    await wrapper.find("form").trigger("submit");
    expect(wrapper.emitted("send")![0]).toEqual([question]);
  });

  it("never overwrites what was typed since", async () => {
    const wrapper = mountInput();
    await wrapper.find("textarea").setValue("something new");

    (wrapper.vm as unknown as { restore: (q: string) => void }).restore("old question");
    await flushPromises();

    expect((wrapper.find("textarea").element as HTMLTextAreaElement).value).toBe("something new");
  });

  it("leaves the box empty after a send that was taken (nothing is restored unasked)", async () => {
    const wrapper = mountInput();
    await wrapper.find("textarea").setValue("a question");

    await wrapper.find("form").trigger("submit");

    expect(wrapper.emitted("send")![0]).toEqual(["a question"]);
    expect((wrapper.find("textarea").element as HTMLTextAreaElement).value).toBe("");
  });
});

describe("picture attachments", () => {
  const restore = (wrapper: ReturnType<typeof mountInput>, question: string) =>
    (wrapper.vm as unknown as { restore: (q: string) => void }).restore(question);
  const picture = (expires: number) => ({
    filename: "photo.png", chars: 0, truncated: false,
    text: `[File file_id: f_photo | image | 1 pages | expires_at: ${expires} | preserve this file_id when delegating]`,
  });
  const allowDownloads = () => useAuthStore().account!.permissions.push("files.download");
  const value = (wrapper: ReturnType<typeof mountInput>) => (wrapper.find("textarea").element as HTMLTextAreaElement).value;

  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => "blob:preview");
    URL.revokeObjectURL = vi.fn();
  });

  it("previews an added picture as a tile that can be removed", async () => {
    upload.mockResolvedValue(uploaded({ filename: "photo.png", kind: "image" }));
    const wrapper = mountInput();

    await wrapper.find("form").trigger("drop", { dataTransfer: drag(["Files"], [file("photo.png")]) });
    await flushPromises();

    expect(wrapper.get(".attachments li img").attributes()).toMatchObject({ src: "blob:preview", alt: "photo.png" });
    await wrapper.get('button[aria-label="Remove photo.png"]').trigger("click");
    expect(wrapper.find(".attachments").exists()).toBe(false);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:preview");
  });

  it("previews the stored picture of a restored question, and leaves a files-only question's box empty", async () => {
    allowDownloads();
    const wrapper = mountInput();

    restore(wrapper, withAttachments("", [picture(2000000000)]));
    await flushPromises();

    expect(wrapper.get(".attachments li img").attributes("src")).toBe("/api/attachments/files/f_photo/content");
    expect(wrapper.find(".attachments").text()).not.toContain("expired");
    expect(value(wrapper)).toBe("");
  });

  it("says when a restored file has expired on the server", async () => {
    const wrapper = mountInput();

    restore(wrapper, withAttachments("Look", [picture(1), {
      filename: "sales.csv", chars: 3, truncated: false,
      text: "[File file_id: f_sheet | table | expires_at: 1 | preserve this file_id when delegating]\nabc",
    }]));
    await flushPromises();

    const rows = wrapper.findAll(".attachments li");
    expect(rows.map((row) => row.text().includes("expired: attach it again"))).toEqual([true, true]);
  });

  it("tells its parent whether it is empty, and can be cleared", async () => {
    const wrapper = mountInput();
    const input = wrapper.vm as unknown as { isEmpty: () => boolean; clear: () => void };
    expect(input.isEmpty()).toBe(true);

    restore(wrapper, withAttachments("Look", [picture(2000000000)]));
    await flushPromises();
    expect(input.isEmpty()).toBe(false);
    input.clear();
    await flushPromises();

    expect(input.isEmpty()).toBe(true);
    expect(value(wrapper)).toBe("");
  });
});

describe("pasting files", () => {
  it("turns a pasted file into an attachment and keeps it out of the text", async () => {
    const wrapper = mountInput();
    const pasted = file("screenshot.png");

    const textarea = wrapper.find("textarea");
    await textarea.trigger("paste", { clipboardData: clipboard([pasted]) });
    await flushPromises();

    expect(upload).toHaveBeenCalledExactlyOnceWith(pasted);
    expect(wrapper.find(".attachments li img").attributes("alt")).toBe("screenshot.png");
    expect((textarea.element as HTMLTextAreaElement).value).toBe("");
  });

  it("prevents the browser's own paste when it took the files", async () => {
    const wrapper = mountInput();
    const event = new Event("paste", { bubbles: true, cancelable: true });
    Object.assign(event, { clipboardData: clipboard([file()]) });

    wrapper.find("textarea").element.dispatchEvent(event);

    expect(event.defaultPrevented).toBe(true);
  });

  it("leaves text alone, even when the clipboard also holds an image (spreadsheet cells)", async () => {
    const wrapper = mountInput();
    const event = new Event("paste", { bubbles: true, cancelable: true });
    Object.assign(event, { clipboardData: clipboard([file()], "a\tb\n1\t2") });

    wrapper.find("textarea").element.dispatchEvent(event);
    await flushPromises();

    expect(event.defaultPrevented).toBe(false);
    expect(upload).not.toHaveBeenCalled();
    expect(wrapper.find(".attachments").exists()).toBe(false);
  });

  it("ignores a paste with no files and no clipboard data", async () => {
    const wrapper = mountInput();

    await wrapper.find("textarea").trigger("paste", { clipboardData: clipboard([]) });
    await wrapper.find("textarea").trigger("paste");

    expect(upload).not.toHaveBeenCalled();
  });

  it("shows a file ember_api could not read as an error chip", async () => {
    upload.mockRejectedValue(new Error("Unsupported file type"));
    const wrapper = mountInput();

    await wrapper.find("textarea").trigger("paste", { clipboardData: clipboard([file("pic.png")]) });
    await flushPromises();

    const chip = wrapper.find(".attachments li");
    expect(chip.classes()).toContain("error");
    expect(chip.text()).toContain("Unsupported file type");
  });
});

describe("attaching a table", () => {
  it("uploads a .csv once and puts the file and table ids in the sent question", async () => {
    upload.mockResolvedValue(uploaded({ filename: "sales.csv", kind: "table", pages: null, text: "extracted", char_count: 9, table: SHEET }));
    const wrapper = mountInput();
    const sheet = file("sales.csv");

    await wrapper.find("form").trigger("drop", { dataTransfer: drag(["Files"], [sheet]) });
    await flushPromises();

    expect(upload).toHaveBeenCalledExactlyOnceWith(sheet);
    expect(wrapper.find(".attachments li").text()).toContain("1,200 rows, 2 columns");
    await wrapper.find("textarea").setValue("total units per region?");
    await wrapper.find("form").trigger("submit");
    const sent = wrapper.emitted("send")![0]![0] as string;
    expect(sent).toContain("[File file_id: file-1 | table |");
    expect(sent).toContain("table_id: tbl-1");
    expect(sent).toContain("extracted");
  });

  it("still attaches the preview, and says so, when the table could not be made", async () => {
    upload.mockResolvedValue(uploaded({ filename: "sales.xlsx", kind: "table", pages: null, text: "extracted", char_count: 9 }));
    const wrapper = mountInput();

    await wrapper.find("form").trigger("drop", { dataTransfer: drag(["Files"], [file("sales.xlsx")]) });
    await flushPromises();

    expect(wrapper.find(".attachments li").classes()).not.toContain("error");
    await wrapper.find("textarea").setValue("summarise");
    await wrapper.find("form").trigger("submit");
    expect(wrapper.emitted("send")![0]![0] as string).toContain("could not be loaded");
  });
});

describe("dropping files anywhere on the composer", () => {
  it("attaches files dropped on the form, not just on the input box", async () => {
    const wrapper = mountInput();
    const dropped = file("notes.txt");

    await wrapper.find("form").trigger("drop", { dataTransfer: drag(["Files"], [dropped]) });
    await flushPromises();

    expect(upload).toHaveBeenCalledExactlyOnceWith(dropped);
  });

  it("highlights the box while files are dragged over, and stops when they leave", async () => {
    const wrapper = mountInput();
    const form = wrapper.find("form");

    await form.trigger("dragover", { dataTransfer: drag(["Files"]) });
    expect(wrapper.find(".box").classes()).toContain("dragging");

    await form.trigger("dragleave", { relatedTarget: null });
    expect(wrapper.find(".box").classes()).not.toContain("dragging");
  });

  it("keeps the highlight when the drag only moves onto a child element", async () => {
    const wrapper = mountInput();
    const form = wrapper.find("form");
    await form.trigger("dragover", { dataTransfer: drag(["Files"]) });

    await form.trigger("dragleave", { relatedTarget: wrapper.find("textarea").element });

    expect(wrapper.find(".box").classes()).toContain("dragging");
  });

  it("takes the drags the chat around it hands over", async () => {
    const wrapper = mountInput();
    const input = wrapper.vm as unknown as {
      onFileDragOver(event: unknown): void; onFileDrop(event: unknown): void; fileDragging: boolean;
    };
    const dropped = file("notes.txt");
    const event = (files: File[] = []) => ({ dataTransfer: drag(["Files"], files), preventDefault: () => undefined });

    input.onFileDragOver(event());
    expect(input.fileDragging).toBe(true);
    input.onFileDrop(event([dropped]));
    await flushPromises();

    expect(input.fileDragging).toBe(false);
    expect(upload).toHaveBeenCalledExactlyOnceWith(dropped);
  });

  it("leaves dragged text alone", async () => {
    const wrapper = mountInput();
    const over = new Event("dragover", { bubbles: true, cancelable: true });
    Object.assign(over, { dataTransfer: drag(["text/plain"]) });
    const drop = new Event("drop", { bubbles: true, cancelable: true });
    Object.assign(drop, { dataTransfer: drag(["text/plain"]) });

    wrapper.find("form").element.dispatchEvent(over);
    wrapper.find("form").element.dispatchEvent(drop);

    expect(over.defaultPrevented).toBe(false);
    expect(drop.defaultPrevented).toBe(false);
    expect(wrapper.find(".box").classes()).not.toContain("dragging");
    expect(upload).not.toHaveBeenCalled();
  });
});

describe("Up and Down walk through the questions asked before", () => {
  const textareaOf = (wrapper: ReturnType<typeof mountInput>) => wrapper.find("textarea").element as HTMLTextAreaElement;
  const press = (wrapper: ReturnType<typeof mountInput>, key: string) => wrapper.find("textarea").trigger("keydown", { key });
  const HISTORY = ["first", "second", "third"];
  const badge = (wrapper: ReturnType<typeof mountInput>) => wrapper.find(".recall");

  it("Up in an empty box brings back the newest question", async () => {
    const wrapper = mountInput({ history: HISTORY });

    await press(wrapper, "ArrowUp");

    expect(textareaOf(wrapper).value).toBe("third");
    expect(badge(wrapper).text()).toContain("3 of 3");
  });

  it("each further Up goes one question older and stops at the oldest", async () => {
    const wrapper = mountInput({ history: HISTORY });

    await press(wrapper, "ArrowUp");
    await press(wrapper, "ArrowUp");
    expect(textareaOf(wrapper).value).toBe("second");
    await press(wrapper, "ArrowUp");
    await press(wrapper, "ArrowUp");

    expect(textareaOf(wrapper).value).toBe("first");
    expect(badge(wrapper).text()).toContain("1 of 3");
  });

  it("Down goes newer again, and past the newest empties the box", async () => {
    const wrapper = mountInput({ history: HISTORY });
    await press(wrapper, "ArrowUp");
    await press(wrapper, "ArrowUp");

    await press(wrapper, "ArrowDown");
    expect(textareaOf(wrapper).value).toBe("third");

    await press(wrapper, "ArrowDown");
    expect(textareaOf(wrapper).value).toBe("");
    expect(badge(wrapper).exists()).toBe(false);
  });

  it("keeps the browser from also moving the caret when it takes a key", async () => {
    const wrapper = mountInput({ history: HISTORY });
    const up = new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true, cancelable: true });
    wrapper.find("textarea").element.dispatchEvent(up);
    await flushPromises();
    const down = new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true });
    wrapper.find("textarea").element.dispatchEvent(down);

    expect(up.defaultPrevented).toBe(true);
    expect(down.defaultPrevented).toBe(true);
  });

  it("Down does nothing when not browsing", async () => {
    const wrapper = mountInput({ history: HISTORY });
    const event = new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true });

    wrapper.find("textarea").element.dispatchEvent(event);

    expect(event.defaultPrevented).toBe(false);
    expect(textareaOf(wrapper).value).toBe("");
  });

  it("never overwrites what is being typed", async () => {
    const wrapper = mountInput({ history: HISTORY });
    await wrapper.find("textarea").setValue("draft");

    await press(wrapper, "ArrowUp");

    expect(textareaOf(wrapper).value).toBe("draft");
    expect(badge(wrapper).exists()).toBe(false);
  });

  it("does nothing when there are no questions yet", async () => {
    const wrapper = mountInput({ history: [] });

    const event = new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true, cancelable: true });
    wrapper.find("textarea").element.dispatchEvent(event);

    expect(textareaOf(wrapper).value).toBe("");
    expect(event.defaultPrevented).toBe(false);
  });

  it("typing over a recalled question ends browsing, so Up no longer replaces it", async () => {
    const wrapper = mountInput({ history: HISTORY });
    await press(wrapper, "ArrowUp");

    await wrapper.find("textarea").setValue("third, edited");
    await press(wrapper, "ArrowUp");

    expect(textareaOf(wrapper).value).toBe("third, edited");
    expect(badge(wrapper).exists()).toBe(false);
  });

  it("lets the arrows move the caret inside a multi-line question first", async () => {
    const wrapper = mountInput({ history: ["one", "line a\nline b"] });
    await press(wrapper, "ArrowUp");
    const el = textareaOf(wrapper);

    el.setSelectionRange(10, 10); // on the second line
    const middle = new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true, cancelable: true });
    el.dispatchEvent(middle);
    expect(middle.defaultPrevented).toBe(false);
    expect(el.value).toBe("line a\nline b");

    el.setSelectionRange(2, 2); // on the first line
    await press(wrapper, "ArrowUp");
    expect(el.value).toBe("one");
  });

  it("Down moves on only from the last line", async () => {
    const wrapper = mountInput({ history: ["line a\nline b", "last"] });
    await press(wrapper, "ArrowUp");
    await press(wrapper, "ArrowUp");
    const el = textareaOf(wrapper);

    el.setSelectionRange(2, 2); // first line: Down belongs to the caret
    const early = new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true });
    el.dispatchEvent(early);
    expect(early.defaultPrevented).toBe(false);
    expect(el.value).toBe("line a\nline b");

    el.setSelectionRange(el.value.length, el.value.length);
    await press(wrapper, "ArrowDown");
    expect(el.value).toBe("last");
  });

  it("starts over when the questions change (another chat)", async () => {
    const wrapper = mountInput({ history: HISTORY });
    await press(wrapper, "ArrowUp");
    expect(badge(wrapper).exists()).toBe(true);

    await wrapper.setProps({ history: ["elsewhere"] });

    expect(badge(wrapper).exists()).toBe(false);
  });

  it("keeps browsing when the same questions arrive again", async () => {
    const wrapper = mountInput({ history: HISTORY });
    await press(wrapper, "ArrowUp");

    await wrapper.setProps({ history: [...HISTORY] });

    expect(badge(wrapper).exists()).toBe(true);
  });

  it("does not browse while an IME is composing", async () => {
    const wrapper = mountInput({ history: HISTORY });
    const event = new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true, cancelable: true });
    Object.defineProperty(event, "isComposing", { value: true });

    wrapper.find("textarea").element.dispatchEvent(event);

    expect(textareaOf(wrapper).value).toBe("");
    expect(event.defaultPrevented).toBe(false);
  });

  it("sends the recalled question when Enter follows, and stops browsing", async () => {
    const wrapper = mountInput({ history: ["again please"] });
    await press(wrapper, "ArrowUp");

    await press(wrapper, "Enter");

    expect(wrapper.emitted("send")).toEqual([["again please"]]);
    expect(badge(wrapper).exists()).toBe(false);
  });
});

describe("the rest of the composer", () => {
  it("Enter sends, Shift+Enter does not", async () => {
    const wrapper = mountInput();
    await wrapper.find("textarea").setValue("hello");

    await wrapper.find("textarea").trigger("keydown", { key: "Enter", shiftKey: true });
    expect(wrapper.emitted("send")).toBeUndefined();

    await wrapper.find("textarea").trigger("keydown", { key: "Enter" });
    expect(wrapper.emitted("send")).toEqual([["hello"]]);
  });

  it("shows Stop (Esc) while an answer runs, and emits stop", async () => {
    const wrapper = mountInput({ busy: true });
    const stop = wrapper.find("button.stop");

    expect(stop.attributes("title")).toBe("Stop (Esc)");
    await stop.trigger("click");

    expect(wrapper.emitted("stop")).toHaveLength(1);
  });

  it("focus() puts the caret in the box (Ctrl+K)", () => {
    const wrapper = mountInput();

    (wrapper.vm as unknown as { focus: () => void }).focus();

    expect(document.activeElement).toBe(wrapper.find("textarea").element);
  });
});

describe("saved prompts", () => {
  const tpl = (id: number, name: string, body: string): PromptTemplate => ({
    id: String(id),
    name,
    body,
    created_at: "2026-01-01T00:00:00",
    updated_at: "2026-01-01T00:00:00",
  });
  const TEMPLATES = [tpl(1, "Summarize", "Summarize this:"), tpl(2, "Code review", "Review this code:\n"), tpl(3, "Review notes", "Turn my notes into a review")];
  const valueOf = (wrapper: ReturnType<typeof mountInput>) => (wrapper.find("textarea").element as HTMLTextAreaElement).value;
  const rows = (wrapper: ReturnType<typeof mountInput>) => wrapper.findAll(".suggestions li[role=option] code").map((c) => c.text());

  it("typing # lists the prompts, filtering by name as you continue", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });

    await wrapper.find("textarea").setValue("#");
    expect(rows(wrapper)).toEqual(["Summarize", "Code review", "Review notes"]);

    await wrapper.find("textarea").setValue("#review");
    expect(rows(wrapper)).toEqual(["Review notes", "Code review"]);
    expect(wrapper.find(".hint").text()).toBe("Tab or Enter inserts the prompt");
  });

  it("asks the parent to load the prompts when # is typed, once per lookup", async () => {
    const wrapper = mountInput();

    await wrapper.find("textarea").setValue("hello");
    expect(wrapper.emitted("templatesNeeded")).toBeUndefined();

    await wrapper.find("textarea").setValue("#");
    await wrapper.find("textarea").setValue("#r");
    expect(wrapper.emitted("templatesNeeded")).toHaveLength(1);

    await wrapper.find("textarea").setValue("");
    await wrapper.find("textarea").setValue("#");
    expect(wrapper.emitted("templatesNeeded")).toHaveLength(2);
  });

  it("Tab puts the highlighted prompt's text in the box", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });
    await wrapper.find("textarea").setValue("#sum");

    await wrapper.find("textarea").trigger("keydown", { key: "Tab" });

    expect(valueOf(wrapper)).toBe("Summarize this:");
    expect(wrapper.find(".suggestions").exists()).toBe(false);
    expect(wrapper.emitted("send")).toBeUndefined();
  });

  it("Enter inserts the prompt instead of sending '#sum'", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });
    await wrapper.find("textarea").setValue("#sum");

    await wrapper.find("textarea").trigger("keydown", { key: "Enter" });

    expect(valueOf(wrapper)).toBe("Summarize this:");
    expect(wrapper.emitted("send")).toBeUndefined();
  });

  it("arrow keys move the highlight before Enter", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });
    await wrapper.find("textarea").setValue("#");

    await wrapper.find("textarea").trigger("keydown", { key: "ArrowDown" });
    await wrapper.find("textarea").trigger("keydown", { key: "Enter" });

    expect(valueOf(wrapper)).toBe("Review this code:\n");
  });

  it("a click on a suggestion inserts it", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });
    await wrapper.find("textarea").setValue("#");

    await wrapper.findAll(".suggestions li[role=option]")[2]!.trigger("mousedown");

    expect(valueOf(wrapper)).toBe("Turn my notes into a review");
  });

  it("with no match, # is just text and Enter sends it", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });
    await wrapper.find("textarea").setValue("#1 thing to fix");

    expect(wrapper.find(".suggestions").exists()).toBe(false);
    await wrapper.find("textarea").trigger("keydown", { key: "Enter" });

    expect(wrapper.emitted("send")).toEqual([["#1 thing to fix"]]);
  });

  it("# in the middle of a message does nothing", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });

    await wrapper.find("textarea").setValue("see issue #12");

    expect(wrapper.find(".suggestions").exists()).toBe(false);
  });

  it("slash commands keep their own suggestions and hint", async () => {
    const wrapper = mountInput({
      templates: TEMPLATES,
      commands: [{ capability: "apps", name: "start", description: "Start an app", tool_name: "t" }],
    });

    await wrapper.find("textarea").setValue("/apps");

    expect(rows(wrapper)).toEqual(["/apps help", "/apps start"]);
    expect(wrapper.find(".hint").text()).toContain("Enter again runs");
  });

  it("offers the built-in commands, even with no tools loaded", async () => {
    const wrapper = mountInput();

    await wrapper.find("textarea").setValue("/");
    expect(rows(wrapper)).toEqual(["/clear", "/compact", "/export", "/share"]);

    await wrapper.find("textarea").setValue("/co");
    expect(rows(wrapper)).toEqual(["/compact"]);
  });

  it("lists the built-ins before /help and the capabilities", async () => {
    const wrapper = mountInput({ commands: [{ capability: "cal", name: "now", description: "Time", tool_name: "t" }] });

    await wrapper.find("textarea").setValue("/");

    expect(rows(wrapper).slice(0, 5)).toEqual(["/clear", "/compact", "/export", "/share", "/help"]);
  });

  describe("slash command groups", () => {
    const COMMANDS = [
      { capability: "cal", name: "now", description: "Time", tool_name: "cal_now" },
      { capability: "email", name: "send", description: "Send", tool_name: "email_send" },
      { capability: "email", name: "list", description: "List", tool_name: "email_list" },
      { capability: "notes", name: "add", description: "Add", tool_name: "notes__add" },
    ];
    const headers = (wrapper: ReturnType<typeof mountInput>) => wrapper.findAll(".suggestions li.group").map((h) => h.text());

    it("puts a header above each group, with the capability's help first", async () => {
      const wrapper = mountInput({ commands: COMMANDS });

      await wrapper.find("textarea").setValue("/");

      expect(headers(wrapper)).toEqual(["Built-in", "cal", "email", "notes (extension)"]);
      expect(rows(wrapper)).toEqual([
        "/clear", "/compact", "/export", "/share", "/help",
        "/cal help", "/cal now",
        "/email help", "/email send", "/email list",
        "/notes help", "/notes add",
      ]);
    });

    it("shows only the groups that match", async () => {
      const wrapper = mountInput({ commands: COMMANDS });

      await wrapper.find("textarea").setValue("/em");

      expect(headers(wrapper)).toEqual(["email"]);
      expect(rows(wrapper)).toEqual(["/email help", "/email send", "/email list"]);
    });

    it("caps the rows at 12 and headers are not rows for the arrow keys", async () => {
      const many = Array.from({ length: 14 }, (_, i) => ({ capability: "apps", name: `c${i}`, description: "", tool_name: `t${i}` }));
      const wrapper = mountInput({ commands: many });

      await wrapper.find("textarea").setValue("/apps");
      expect(rows(wrapper)).toHaveLength(12);

      await wrapper.find("textarea").trigger("keydown", { key: "ArrowDown" });
      expect(wrapper.findAll(".suggestions li[role=option]")[1]!.classes()).toContain("active");
      expect(wrapper.find(".suggestions li.group").attributes("role")).toBe("presentation");
    });
  });

  it("picking a built-in puts it in the box, and Enter sends it", async () => {
    const wrapper = mountInput();
    await wrapper.find("textarea").setValue("/exp");

    await wrapper.find("textarea").trigger("keydown", { key: "Tab" });
    expect(valueOf(wrapper)).toBe("/export ");

    await wrapper.find("textarea").trigger("keydown", { key: "Enter" });
    expect(wrapper.emitted("send")).toEqual([["/export"]]);
  });

  it("Enter and Right Arrow at the end complete a half-typed command; Enter runs a written-out one", async () => {
    const wrapper = mountInput();
    const box = wrapper.find("textarea");

    await box.setValue("/sha");
    await box.trigger("keydown", { key: "Enter" });
    expect(valueOf(wrapper)).toBe("/share ");
    expect(wrapper.emitted("send")).toBeUndefined();

    await box.setValue("/exp");
    await box.trigger("keydown", { key: "ArrowRight" });
    expect(valueOf(wrapper)).toBe("/export ");

    await box.setValue("/export");
    await box.trigger("keydown", { key: "Enter" });
    expect(wrapper.emitted("send")).toEqual([["/export"]]);
  });

  it("keeps the highlighted suggestion in view when the arrows move it", async () => {
    const commands = ["a", "b", "c", "d"].map((name) => ({
      capability: "apps",
      name,
      description: name,
      tool_name: name,
    }));
    const wrapper = mountInput({ commands });
    // jsdom has no layout: rows are 30px tall in a 60px box, so row 2+ overflow.
    const props = {
      offsetTop: { get: function (this: HTMLElement) { return [...this.parentElement!.children].indexOf(this) * 30; } },
      offsetHeight: { get: () => 30 },
      clientHeight: { get: () => 60 },
    };
    for (const [key, desc] of Object.entries(props)) Object.defineProperty(HTMLElement.prototype, key, { ...desc, configurable: true });

    try {
      await wrapper.find("textarea").setValue("/apps");
      const box = wrapper.find<HTMLElement>(".options").element;
      for (let i = 0; i < 3; i++) await wrapper.find("textarea").trigger("keydown", { key: "ArrowDown" });
      await flushPromises();
      expect(box.scrollTop).toBe(94); // row 3 sits below the group header and ends at 150: 150 - 60 + 4 padding

      const rows = wrapper.findAll(".suggestions li[role=option]").length;
      for (let i = 3; i < rows; i++) await wrapper.find("textarea").trigger("keydown", { key: "ArrowDown" }); // wraps to row 0
      await flushPromises();
      expect(box.scrollTop).toBeLessThanOrEqual(0);
    } finally {
      for (const key of Object.keys(props)) delete (HTMLElement.prototype as unknown as Record<string, unknown>)[key];
    }
  });

  it("sits above the chat settings menu", () => {
    const css = inputSource;
    const menu = menuSource;
    const z =(source: string, selector: string) =>
      Number(new RegExp(`${selector}\\s*\\{[^}]*z-index:\\s*(\\d+)`).exec(source)![1]);

    expect(z(css, "\\.suggestions")).toBeGreaterThan(z(menu, "\\.settings-menu"));
  });

  describe("a command's parameters", () => {
    const COMMAND = { capability: "apps", name: "start", description: "Start an app", tool_name: "apps_start" };
    const SCHEMA = {
      type: "object",
      required: ["name"],
      properties: {
        name: { type: "string", description: "App to start", examples: ["web", "api"] },
        mode: { type: "string", enum: ["fast", "slow"] },
        verbose: { type: "boolean" },
      },
    };

    async function typing(value: string) {
      const schemaFor = vi.fn().mockResolvedValue(SCHEMA);
      const wrapper = mountInput({ commands: [COMMAND], schemaFor });
      await wrapper.find("textarea").setValue(value);
      await flushPromises();
      return { wrapper, schemaFor };
    }

    it("suggests the parameters once the command is typed", async () => {
      const { wrapper, schemaFor } = await typing("/apps start ");

      expect(schemaFor).toHaveBeenCalledWith(COMMAND);
      expect(rows(wrapper)).toEqual(["name=", "mode=", "verbose="]);
      expect(wrapper.find("li[role=option] span").text()).toBe("required · App to start");
    });

    it("leaves out parameters already given", async () => {
      const { wrapper } = await typing("/apps start name=web m");

      expect(rows(wrapper)).toEqual(["mode="]);
    });

    it("suggests a parameter's choices, examples or true/false after its =", async () => {
      expect(rows((await typing("/apps start mode=")).wrapper)).toEqual(["mode=fast", "mode=slow"]);
      expect(rows((await typing("/apps start name=w")).wrapper)).toEqual(["name=web"]);
      expect(rows((await typing("/apps start verbose=")).wrapper)).toEqual(["verbose=true", "verbose=false"]);
    });

    it("Tab completes only the word being typed", async () => {
      const { wrapper } = await typing("/apps start name=web mo");

      await wrapper.find("textarea").trigger("keydown", { key: "Tab" });

      expect(valueOf(wrapper)).toBe("/apps start name=web mode=");
    });

    it("Tab after a value ends the word with a space", async () => {
      const { wrapper } = await typing("/apps start mode=sl");

      await wrapper.find("textarea").trigger("keydown", { key: "Tab" });

      expect(valueOf(wrapper)).toBe("/apps start mode=slow ");
    });

    it("suggests nothing inside an open quote or for a tool without parameters", async () => {
      expect(rows((await typing('/apps start name="a ')).wrapper)).toEqual([]);
      const schemaFor = vi.fn().mockResolvedValue(null);
      const wrapper = mountInput({ commands: [COMMAND], schemaFor });
      await wrapper.find("textarea").setValue("/apps start ");
      await flushPromises();
      expect(wrapper.find(".suggestions").exists()).toBe(false);
    });
  });

  it("the picker button inserts a prompt into an empty box, or after typed text on a new line", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });

    await wrapper.find("button.trigger").trigger("click");
    await wrapper.findAll(".picker .item")[0]!.trigger("click");
    expect(valueOf(wrapper)).toBe("Summarize this:");

    await wrapper.find("textarea").setValue("Here is my text");
    await wrapper.find("button.trigger").trigger("click");
    await wrapper.findAll(".picker .item")[0]!.trigger("click");
    expect(valueOf(wrapper)).toBe("Here is my text\nSummarize this:");
  });

  it("opening the picker asks the parent to load the prompts", async () => {
    const wrapper = mountInput();

    await wrapper.find("button.trigger").trigger("click");

    expect(wrapper.emitted("templatesNeeded")).toHaveLength(1);
  });

  it("Manage opens the dialog with no draft; Save current text offers what is typed", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });

    await wrapper.find("button.trigger").trigger("click");
    await wrapper.findAll(".picker .foot button")[1]!.trigger("click"); // Manage
    expect(wrapper.emitted("manageTemplates")).toEqual([[""]]);

    await wrapper.find("textarea").setValue("  a prompt I keep retyping  ");
    await wrapper.find("button.trigger").trigger("click");
    await wrapper.findAll(".picker .foot button")[0]!.trigger("click"); // Save current text
    expect(wrapper.emitted("manageTemplates")![1]).toEqual(["a prompt I keep retyping"]);
  });

  it("Save current text is off while the box is empty", async () => {
    const wrapper = mountInput({ templates: TEMPLATES });

    await wrapper.find("button.trigger").trigger("click");

    expect(wrapper.findAll(".picker .foot button")[0]!.attributes("disabled")).toBeDefined();
  });

  it("insertText() is what the parent can call to add text", async () => {
    const wrapper = mountInput();
    await wrapper.find("textarea").setValue("first");

    (wrapper.vm as unknown as { insertText: (text: string) => void }).insertText("second");
    await flushPromises();

    expect(valueOf(wrapper)).toBe("first\nsecond");
  });
});

describe("the tools row", () => {
  it("holds attach, saved prompts, the page's own controls and Send under the text box", () => {
    const wrapper = mount(ChatInput, {
      props: { busy: false },
      slots: { tools: '<span class="page-control">Settings</span>' },
      attachTo: document.body,
    });

    const row = wrapper.get(".box .tools");
    expect(row.element.previousElementSibling).toBe(wrapper.get("textarea").element);
    expect(row.find(".attach").exists()).toBe(true);
    expect(row.find(".picker").exists()).toBe(true);
    expect(row.find(".page-control").text()).toBe("Settings");
    expect(row.find("button.send").exists()).toBe(true);
  });

  it("swaps Send for Stop in the same row while an answer is being written", () => {
    const wrapper = mountInput({ busy: true });

    expect(wrapper.find(".tools button.stop").exists()).toBe(true);
    expect(wrapper.find("button.send").exists()).toBe(false);
  });
});


describe("the suggested next prompt", () => {
  const valueOf = (wrapper: ReturnType<typeof mountInput>) => (wrapper.find("textarea").element as HTMLTextAreaElement).value;
  const placeholder = (wrapper: ReturnType<typeof mountInput>) => wrapper.find("textarea").attributes("placeholder");

  it("is the placeholder while the box is empty", () => {
    const wrapper = mountInput({ suggestion: "Tell me more" });

    expect(placeholder(wrapper)).toBe("Tell me more");
    expect(wrapper.find(".recall").text()).toBe("Tab, → or Enter to use the suggestion");
  });

  it("Right Arrow and Enter take it too, without sending", async () => {
    for (const key of ["ArrowRight", "Enter"]) {
      const wrapper = mountInput({ suggestion: "Tell me more" });

      await wrapper.find("textarea").trigger("keydown", { key });

      expect(valueOf(wrapper)).toBe("Tell me more");
      expect(wrapper.emitted("suggestionUsed")).toHaveLength(1);
      expect(wrapper.emitted("send")).toBeUndefined();
    }
  });

  it("keeps the usual placeholder without one", () => {
    const wrapper = mountInput();

    expect(placeholder(wrapper)).toContain("Ask something");
    expect(wrapper.find(".recall").exists()).toBe(false);
  });

  it("gives way to what is typed and comes back when the box is emptied", async () => {
    const wrapper = mountInput({ suggestion: "Tell me more" });

    await wrapper.find("textarea").setValue("hel");
    expect(placeholder(wrapper)).toContain("Ask something");
    expect(wrapper.find(".recall").exists()).toBe(false);
    await wrapper.find("textarea").setValue("");

    expect(placeholder(wrapper)).toBe("Tell me more");
  });

  it("Tab puts it in the box and tells the parent, without sending", async () => {
    const wrapper = mountInput({ suggestion: "Tell me more" });

    await wrapper.find("textarea").trigger("keydown", { key: "Tab" });

    expect(valueOf(wrapper)).toBe("Tell me more");
    expect(wrapper.emitted("suggestionUsed")).toHaveLength(1);
    expect(wrapper.emitted("send")).toBeUndefined();
  });

  it("can be edited after Tab, then sent as typed", async () => {
    const wrapper = mountInput({ suggestion: "Tell me more" });
    await wrapper.find("textarea").trigger("keydown", { key: "Tab" });

    await wrapper.find("textarea").setValue("Tell me more about Dune");
    await wrapper.find("textarea").trigger("keydown", { key: "Enter" });

    expect(wrapper.emitted("send")).toEqual([["Tell me more about Dune"]]);
  });

  it("Tab does nothing special when something is typed, or with Shift, or while composing", async () => {
    const wrapper = mountInput({ suggestion: "Tell me more" });
    await wrapper.find("textarea").setValue("my own words");

    await wrapper.find("textarea").trigger("keydown", { key: "Tab" });
    expect(valueOf(wrapper)).toBe("my own words");

    await wrapper.find("textarea").setValue("");
    await wrapper.find("textarea").trigger("keydown", { key: "Tab", shiftKey: true });
    await wrapper.find("textarea").trigger("keydown", { key: "Tab", isComposing: true });
    expect(valueOf(wrapper)).toBe("");
    expect(wrapper.emitted("suggestionUsed")).toBeUndefined();
  });

  it("Tab does nothing without a suggestion", async () => {
    const wrapper = mountInput();

    await wrapper.find("textarea").trigger("keydown", { key: "Tab" });

    expect(valueOf(wrapper)).toBe("");
    expect(wrapper.emitted("suggestionUsed")).toBeUndefined();
  });
});


describe("stored attachments", () => {
  it("sends file ids in attachment order even without a text preview", async () => {
    const wrapper = mountInput();
    upload.mockResolvedValueOnce(uploaded({ file_id: "first" }));
    upload.mockResolvedValueOnce(uploaded({ filename: "photo.png", file_id: "second", kind: "image", pages: 1 }));
    await wrapper.find("textarea").trigger("paste", { clipboardData: clipboard([file("scan.pdf"), file("photo.png")]) });
    await flushPromises();
    await wrapper.find("form").trigger("submit");
    const sent = wrapper.emitted("send")![0]![0] as string;
    expect(sent.indexOf("file_id: first")).toBeLessThan(sent.indexOf("file_id: second"));
    expect(sent).toContain("No text preview available");
    expect(sent.slice(sent.indexOf('[[ATTACHMENT filename="photo.png"'))).toContain("[File file_id: second | image | 1 pages");
  });
  it("shows storage errors instead of sending a misleading text-only file", async () => {
    upload.mockRejectedValue(new Error("File storage is unavailable"));
    const wrapper = mountInput();
    await wrapper.find("textarea").trigger("paste", { clipboardData: clipboard([file("scan.pdf")]) });
    await flushPromises();
    expect(wrapper.find(".attachments li").classes()).toContain("error");
    expect(wrapper.find(".attachments li").text()).toContain("File storage is unavailable");
    await wrapper.find("form").trigger("submit");
    expect(wrapper.emitted("send")).toBeUndefined();
  });
});

describe("reading a stored document", () => {
  async function attach(over: Partial<AttachmentFile>) {
    upload.mockResolvedValueOnce(uploaded(over));
    const wrapper = mountInput();
    await wrapper.find("textarea").trigger("paste", { clipboardData: clipboard([file(over.filename ?? "scan.pdf")]) });
    await flushPromises();
    return wrapper;
  }
  async function sent(wrapper: ReturnType<typeof mountInput>) {
    await wrapper.find("form").trigger("submit");
    return wrapper.emitted("send")![0]![0] as string;
  }
  const noReader = () => { useToolConnectionsStore().status = { reader: { ready: false, reason: "Reader is not set up." } }; };

  it("says a scan's pages are attached and offers no button", async () => {
    const wrapper = await attach({ read: "pages", pages: 12 });
    expect(wrapper.find(".attachments li").text()).toContain("first 10 of 12 pages attached");
    expect(wrapper.find("button.ocr").exists()).toBe(false);
    expect(await sent(wrapper)).toContain("| pdf | 12 pages | scan |");
  });

  it("attaches a text PDF's pages by itself and keeps its preview", async () => {
    const wrapper = await attach({ text: "typed", char_count: 5 });
    expect(wrapper.find(".attachments li").text()).toContain("(2 pages attached · available for PDF tools)");
    expect(wrapper.find("button.ocr").exists()).toBe(false);
    const question = await sent(wrapper);
    expect(question).toContain("| pdf | 2 pages | scan |");
    expect(question).toContain("typed");
  });

  it("replaces an image's preview with what Reader read", async () => {
    readDocument.mockResolvedValue({ filename: "photo.png", text: "OCR words", char_count: 9, truncated: false, read: "reader" });
    const wrapper = await attach({ filename: "photo.png", kind: "image", pages: 1, text: "old preview", char_count: 11 });
    expect(wrapper.find("button.ocr").text()).toBe("Read with OCR");
    await wrapper.find("button.ocr").trigger("click");
    await flushPromises();
    expect(wrapper.find(".attachments li").text()).toContain("read by Reader");
    const question = await sent(wrapper);
    expect(question).toContain("preserve this file_id when delegating]\nOCR words");
    expect(question).not.toContain("old preview");
  });

  it("counts a single page in the singular", async () => {
    const wrapper = await attach({ filename: "photo.png", kind: "image", pages: 1 });
    expect(wrapper.find(".attachments li").text()).toContain("(1 page · available for PDF tools)");
  });

  it("offers no button on an image without Reader", async () => {
    noReader();
    const wrapper = await attach({ filename: "photo.png", kind: "image", pages: 1 });
    expect(wrapper.find("button.ocr").exists()).toBe(false);
  });

  it("uploads audio like any file, even when Scribe is not ready", async () => {
    useToolConnectionsStore().status = { scribe: { ready: false, reason: "Scribe is not set up." } };
    const wrapper = await attach({ filename: "voice.mp3", kind: "audio", pages: null, read: "listen" });
    expect(upload).toHaveBeenCalledOnce();
    expect(wrapper.find(".attachments li").text()).toContain("will be transcribed");
    expect(await sent(wrapper)).toContain("| audio | listen |");
  });

  it("says when Reader cannot read an image", async () => {
    readDocument.mockResolvedValue({ filename: "photo.png", text: "", char_count: 0, truncated: false, read: "pages" });
    const wrapper = await attach({ filename: "photo.png", kind: "image", pages: 1 });
    await wrapper.find("button.ocr").trigger("click");
    await flushPromises();
    expect(wrapper.find(".attachments li").text()).toContain("The model still sees the image");
    expect(await sent(wrapper)).not.toContain("| scan |");
  });
});

describe("the triage question button", () => {
  it("asks the page to open the form", async () => {
    const wrapper = mountInput();

    await wrapper.get('[aria-label="Ask a multiple choice or yes or no question"]').trigger("click");

    expect(wrapper.emitted("triage")).toHaveLength(1);
  });
});


it("keeps ready attachments through a slash command and sends them with the next question", async () => {
  const wrapper = mountInput();
  const question = withAttachments("Read this", [{ filename: "notes.txt", chars: 5, truncated: false, text: "hello" }]);
  (wrapper.vm as unknown as { restore: (q: string) => void }).restore(question);
  await flushPromises();
  await wrapper.find("textarea").setValue("/help");
  await wrapper.find("form").trigger("submit");
  expect(wrapper.emitted("send")![0]).toEqual(["/help"]);
  expect(wrapper.find(".attachments li").text()).toContain("notes.txt");
  await wrapper.find("textarea").setValue("Read this");
  await wrapper.find("form").trigger("submit");
  expect(wrapper.emitted("send")![1]).toEqual([question]);
  expect(wrapper.find(".attachments").exists()).toBe(false);
});

it("labels the message composer independently of its suggested question", () => {
  const wrapper = mountInput({ suggestion: "What happened?" });
  const id = wrapper.find("textarea").attributes("aria-labelledby");
  expect(id).toBeTruthy();
  expect(document.getElementById(id!)?.textContent).toBe("Message");
});

it("toggles independent prompts from the button beside Send", async () => {
  const wrapper = mountInput({ independent: false });
  const button = wrapper.get("button.independent");
  expect(button.attributes("aria-pressed")).toBe("false");
  await button.trigger("click");
  expect(wrapper.emitted("update:independent")).toEqual([[true]]);
  await wrapper.setProps({ independent: true });
  expect(wrapper.get("button.independent").attributes("aria-pressed")).toBe("true");
});

it("warns that requests are standalone only while independent prompts is on", async () => {
  const wrapper = mountInput({ independent: false });
  expect(wrapper.find(".independent-note").exists()).toBe(false);
  await wrapper.setProps({ independent: true });
  expect(wrapper.get(".independent-note").text()).toContain("does not include the earlier messages");
});

it("turns the message box border while an answer is written", () => {
  expect(mountInput({ busy: true }).get(".box").classes()).toContain("working");
  expect(mountInput().get(".box").classes()).not.toContain("working");
});

describe("queueing while an answer is written", () => {
  const waiting = [{ id: 1, question: "first waiting" }, { id: 2, question: withAttachments("with a file", [{ filename: "a.txt", chars: 1, truncated: false, text: "x" }]) }];
  const box = (wrapper: ReturnType<typeof mountInput>) => wrapper.find("textarea").element as HTMLTextAreaElement;
  const enter = (wrapper: ReturnType<typeof mountInput>) => wrapper.find("textarea").trigger("keydown", { key: "Enter" });

  it("Enter sends the message to the queue, empties the box and says so", async () => {
    const wrapper = mountInput({ busy: true, queueing: true });
    await wrapper.find("textarea").setValue("later");
    await enter(wrapper);

    expect(wrapper.emitted("send")).toEqual([["later"]]);
    expect(box(wrapper).value).toBe("");
    expect(wrapper.get(".queue-status").text()).toBe("Message queued. 1 waiting.");
  });

  it.each([
    ["a slash command", { }, "/clear", "Slash commands"],
    ["a retried question", { retrying: true }, "again", "retried question"],
    ["a full queue", { queued: Array.from({ length: 10 }, (_, i) => ({ id: i, question: `q${i}` })) }, "more", "queue is full"],
  ])("keeps %s in the box and says why", async (_name, props, typed, reason) => {
    const wrapper = mountInput({ busy: true, queueing: true, ...props });
    await wrapper.find("textarea").setValue(typed);
    await wrapper.find("form").trigger("submit");

    expect(wrapper.emitted("send")).toBeUndefined();
    expect(box(wrapper).value).toBe(typed);
    expect(wrapper.get(".queue-note").text()).toContain(reason);
  });

  it("shows Queue beside Stop only for a message that can wait", async () => {
    const wrapper = mountInput({ busy: true, queueing: true });
    expect(wrapper.find("button.queue").exists()).toBe(false);
    expect(wrapper.find(".queue-slot").exists()).toBe(true);

    await wrapper.find("textarea").setValue("later");
    expect(wrapper.find("button.queue").attributes("aria-label")).toBe("Queue message");
    expect(wrapper.find("button.stop").exists()).toBe(true);

    await wrapper.find("textarea").setValue("/clear");
    expect(wrapper.find("button.queue").exists()).toBe(false);
  });

  it("puts a waiting message back into an empty box, files included", async () => {
    const wrapper = mountInput({ busy: true, queueing: true, queued: waiting });
    expect(wrapper.get(".queued").text()).toContain("1 file");

    await wrapper.findAll(".queued button.edit")[1]!.trigger("click");

    expect(box(wrapper).value).toBe("with a file");
    expect(wrapper.find(".attachments").text()).toContain("a.txt");
    expect(wrapper.emitted("unqueue")).toEqual([[2]]);
    expect(wrapper.find(".queued button.edit").attributes("disabled")).toBeDefined();
  });

  it("removes a message, and offers Send now only while paused", async () => {
    const wrapper = mountInput({ queued: waiting });
    expect(wrapper.find("button.send-now").exists()).toBe(false);
    await wrapper.find(".queued button.remove").trigger("click");
    expect(wrapper.emitted("unqueue")).toEqual([[1]]);

    await wrapper.setProps({ queuePaused: true });
    await wrapper.get("button.send-now").trigger("click");
    expect(wrapper.emitted("sendQueued")).toHaveLength(1);
  });
});
