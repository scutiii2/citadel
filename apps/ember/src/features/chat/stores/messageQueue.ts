import { reactive } from "vue";

/** Most messages one chat can have waiting. */
export const MAX_QUEUED = 10;

export interface QueuedMessage {
  id: number;
  /** Exactly what will be sent, attachment blocks included. */
  question: string;
}

interface ChatQueue {
  items: QueuedMessage[];
  paused: boolean;
}

/** Messages waiting for an answer to finish: one first-in, first-out queue per chat, in memory only.
 * A chat without waiting messages has no entry, so an empty queue is never paused. This only keeps
 * the queues; the chat store decides when a message is sent. */
export function createMessageQueues() {
  const queues = reactive(new Map<string, ChatQueue>());
  let nextId = 1;

  function forgetEmpty(chatId: string): void {
    if (queues.get(chatId)?.items.length === 0) queues.delete(chatId);
  }

  return {
    items: (chatId: string | null): QueuedMessage[] => (chatId === null ? [] : (queues.get(chatId)?.items ?? [])),
    isPaused: (chatId: string | null): boolean => chatId !== null && queues.get(chatId)?.paused === true,
    /** Whether the chat has messages that go out on their own. */
    isWaiting: (chatId: string | null): boolean => chatId !== null && queues.get(chatId)?.paused === false,
    /** False when the queue is full. */
    add(chatId: string, question: string): boolean {
      const queue = queues.get(chatId);
      if (queue && queue.items.length >= MAX_QUEUED) return false;
      const item = { id: nextId++, question };
      if (queue) queue.items.push(item);
      else queues.set(chatId, { items: [item], paused: false });
      return true;
    },
    /** Removes and returns the oldest message, unless the queue is paused. */
    takeNext(chatId: string): QueuedMessage | undefined {
      const queue = queues.get(chatId);
      if (!queue || queue.paused) return undefined;
      const item = queue.items.shift();
      forgetEmpty(chatId);
      return item;
    },
    /** A message that was not taken goes back to the front, and the queue waits for the user. */
    putBack(chatId: string, item: QueuedMessage): void {
      queues.set(chatId, { items: [item, ...(queues.get(chatId)?.items ?? [])], paused: true });
    },
    remove(chatId: string, itemId: number): void {
      const queue = queues.get(chatId);
      if (!queue) return;
      queue.items = queue.items.filter((item) => item.id !== itemId);
      forgetEmpty(chatId);
    },
    pause(chatId: string): void {
      const queue = queues.get(chatId);
      if (queue) queue.paused = true;
    },
    resume(chatId: string): void {
      const queue = queues.get(chatId);
      if (queue) queue.paused = false;
    },
    drop(chatId: string): void {
      queues.delete(chatId);
    },
    clear(): void {
      queues.clear();
    },
  };
}
