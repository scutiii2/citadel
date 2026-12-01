import { flushPromises } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { chatsClient, type ChatSummary } from "../api/ChatsClient";
import { ApiError } from "../../../api/http";
import { useAuthStore } from "../../../stores/auth";
import { watchTurn } from "../services/turnStream";
import { useChatStore } from "./chat";
import { MAX_QUEUED } from "./messageQueue";

vi.mock("../api/ChatsClient", () => ({
  chatsClient: {
    list: vi.fn(), get: vi.fn(), startTurn: vi.fn(), cancel: vi.fn(), search: vi.fn(),
    remove: vi.fn(), removeAll: vi.fn(), suggestion: vi.fn(),
  },
}));
vi.mock("../services/turnStream", () => ({ watchTurn: vi.fn() }));

const client = vi.mocked(chatsClient);
type Watch = Parameters<typeof watchTurn>;
type ChatDetail = Awaited<ReturnType<typeof chatsClient.get>>;

/** One watched answer, ended by the test. */
interface Turn {
  id: string;
  onEvent: Watch[2];
  signal: AbortSignal;
  resolve: (end: Awaited<ReturnType<typeof watchTurn>>) => void;
  reject: (error: Error) => void;
}
let turns: Turn[] = [];
let running: Set<string>;

const ACCOUNT = { id: 1, username: "root", email: "root@example.com", email_verified: true, roles: [], permissions: ["chat.use"] };

function summary(id: string): ChatSummary {
  return {
    id, title: `Chat ${id}`, agent_id: "a1", message_count: 0,
    created_at: "2026-01-01T00:00:00", updated_at: "2026-01-01T00:00:00", running: running.has(id),
  };
}
const detail = (id: string): ChatDetail => ({ ...summary(id), messages: [] }) as ChatDetail;

/** The questions ember_api was asked to answer, as [chat, text]. */
const asked = (): [string, string][] => client.startTurn.mock.calls.map(([id, body]) => [id, body.question]);

async function setup(ids = ["c1", "c2"]) {
  setActivePinia(createPinia());
  useAuthStore().account = ACCOUNT;
  client.list.mockResolvedValue(ids.map(summary));
  const chat = useChatStore();
  await flushPromises();
  await chat.selectChat("c1");
  return chat;
}

/** c1 with a running answer and `waiting` queued behind it. */
async function answering(...waiting: string[]) {
  const chat = await setup();
  await chat.send("first");
  for (const question of waiting) chat.queueMessage(question);
  return chat;
}

/** The newest watched answer ends. */
async function end(how: "answered" | "stopped" | "failed"): Promise<void> {
  const turn = turns[turns.length - 1]!;
  running.delete(turn.id);
  if (how === "failed") turn.onEvent({ type: "error", message: "down", sequence: 9 } as Parameters<Watch[2]>[0]);
  else turn.onEvent({ type: "final", cancelled: how === "stopped", sequence: 9 } as Parameters<Watch[2]>[0]);
  turn.resolve("done");
  await flushPromises();
}

const waiting = (chat: ReturnType<typeof useChatStore>): string[] => chat.queued.map((q) => q.question);

beforeEach(() => {
  localStorage.clear();
  vi.clearAllMocks();
  turns = [];
  running = new Set();
  client.get.mockImplementation(async (id) => detail(id));
  client.startTurn.mockImplementation(async (id) => {
    running.add(id);
    return { chat: summary(id), sequence: 1 };
  });
  client.suggestion.mockResolvedValue({ text: "next?" });
  client.search.mockResolvedValue([]);
  client.remove.mockResolvedValue(undefined);
  client.removeAll.mockResolvedValue(undefined);
  client.cancel.mockResolvedValue({ cancelled: true });
  vi.mocked(watchTurn).mockImplementation((id, _after, onEvent, signal) =>
    new Promise((resolve, reject) => {
      turns.push({ id, onEvent, signal, resolve, reject });
      signal.addEventListener("abort", () => resolve("aborted"));
    }));
});

describe("the message queue", () => {
  it("sends one message per answered turn, oldest first, without asking for a suggestion in between", async () => {
    const chat = await answering("two", "three");
    client.suggestion.mockClear();

    await end("answered");
    expect(asked()).toEqual([["c1", "first"], ["c1", "two"]]);
    expect(waiting(chat)).toEqual(["three"]);

    await end("answered");
    expect(asked().at(-1)).toEqual(["c1", "three"]);
    expect(chat.queued).toEqual([]);
    expect(client.suggestion).not.toHaveBeenCalled();

    await end("answered");
    expect(asked()).toHaveLength(3);
    expect(client.suggestion).toHaveBeenCalledTimes(1);
  });

  it("keeps the order when a message arrives between an answer and the next send", async () => {
    const chat = await answering("two");
    let reload!: (value: ChatDetail) => void;
    client.get.mockImplementationOnce(() => new Promise((resolve) => (reload = resolve)));
    await end("answered");

    expect(chat.busy).toBe(false);
    expect(chat.queueing).toBe(true);
    expect(chat.queueMessage("three")).toBe(true);
    reload(detail("c1"));
    await flushPromises();

    expect(asked().at(-1)).toEqual(["c1", "two"]);
    expect(waiting(chat)).toEqual(["three"]);
  });

  it.each(["stopped", "failed"] as const)("waits for the user after a %s turn, until Send now", async (how) => {
    const chat = await answering("two", "three");
    await end(how);

    expect(asked()).toHaveLength(1);
    expect(chat.queuePaused).toBe(true);
    expect(chat.queueing).toBe(false); // a normal send goes straight out

    await chat.sendQueuedNow();
    expect(asked().at(-1)).toEqual(["c1", "two"]);
    expect(chat.queuePaused).toBe(false);
  });

  it("pauses as soon as Stop is pressed, even when the answer finishes first", async () => {
    const chat = await answering("two");
    await chat.stop();
    await end("answered");

    expect(asked()).toHaveLength(1);
    expect(chat.queuePaused).toBe(true);
  });

  it("waits for the user when the live answer is lost", async () => {
    const chat = await answering("two");
    turns[0]!.reject(new Error("network"));
    await flushPromises();

    expect(chat.queuePaused).toBe(true);
    expect(asked()).toHaveLength(1);
  });

  it("puts a refused message back at the front and pauses", async () => {
    const chat = await answering("two", "three");
    client.startTurn.mockRejectedValueOnce(new ApiError(409, "An answer is still being written for this chat"));
    await end("answered");

    expect(waiting(chat)).toEqual(["two", "three"]);
    expect(chat.queuePaused).toBe(true);
    expect(chat.sendError).toBe("An answer is still being written for this chat");
  });

  it("never sends into another chat, and waits when its chat is opened again", async () => {
    const chat = await answering("two");
    await chat.selectChat("c2");
    running.delete("c1"); // the answer ends while c2 is open
    expect(chat.queued).toEqual([]);

    client.list.mockResolvedValue(["c1", "c2"].map(summary));
    await chat.reload();
    await chat.selectChat("c1");

    expect(asked()).toHaveLength(1);
    expect(waiting(chat)).toEqual(["two"]);
    expect(chat.queuePaused).toBe(true);
  });

  it("keeps going when the user comes back while the answer is still running", async () => {
    const chat = await answering("two");
    await chat.selectChat("c2");
    await chat.selectChat("c1");
    expect(chat.queuePaused).toBe(false);

    await end("answered");
    expect(asked().at(-1)).toEqual(["c1", "two"]);
  });

  it("takes at most ten messages", async () => {
    const chat = await answering(...Array.from({ length: MAX_QUEUED }, (_, i) => `q${i}`));

    expect(chat.queueMessage("one too many")).toBe(false);
    expect(chat.queued).toHaveLength(MAX_QUEUED);
    expect(chat.sendError).toContain("queue is full");
  });

  it("is forgotten when its chat is deleted", async () => {
    const chat = await answering("two");
    chat.deleteChats(["c1"]);
    await chat.selectChat("c2");
    expect(chat.queued).toEqual([]);
  });

  it("is forgotten when every chat is deleted", async () => {
    const chat = await answering("two");
    chat.deleteAllChats();
    expect(chat.queued).toEqual([]);
    expect(chat.queueing).toBe(false);
  });

  it("is forgotten when its folder is deleted", async () => {
    const chat = await answering("two");
    chat.sortedConversations.find((c) => c.id === "c1")!.folderId = 7;
    chat.forgetFolder(7);
    expect(chat.queued).toEqual([]);
  });

  it("is forgotten when the account loses chat.use", async () => {
    const chat = await answering("two");
    useAuthStore().account = { ...ACCOUNT, permissions: [] };
    await flushPromises();
    expect(chat.queued).toEqual([]);
  });

  it("goes with a new chat whose first question was refused", async () => {
    const chat = await setup();
    chat.newChat();
    let refuse!: (error: Error) => void;
    client.startTurn.mockImplementationOnce(() => new Promise((_resolve, reject) => (refuse = reject)));
    const sending = chat.send("first");
    const id = chat.activeId!;
    expect(chat.queueMessage("two")).toBe(true);

    refuse(new ApiError(503, "No entry agent registered"));
    await sending;

    expect(chat.activeId).toBeNull();
    expect(chat.sortedConversations.some((c) => c.id === id)).toBe(false);
    expect(chat.queued).toEqual([]);
  });
});
