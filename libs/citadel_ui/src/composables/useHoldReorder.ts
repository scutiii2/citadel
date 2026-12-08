// The sidebar's hold-to-reorder for any list (styles: @citadel/ui/holdReorder.css): hold, everything shakes, the others make room
// around a dashed slot, and a lifted copy of the held item follows the pointer.
import { computed, onBeforeUnmount, onMounted, ref, type ComputedRef, type Ref } from "vue";

const HOLD_MS = 100;
const EDGE = 64;
/** Pressing these does their own job; it never picks the item up. */
const CONTROLS = "button, input, select, label, a";

interface Options<T> {
  items: () => readonly T[];
  key: (item: T) => string;
  move: (from: number, to: number) => void;
  /** Released without dragging. */
  press?: (index: number) => void;
}

interface HoldReorder<T> {
  /** The order to render: while an item is held, the others already make room at the target. */
  shown: ComputedRef<readonly T[]>;
  pulling: Ref<number | null>;
  heldKey: ComputedRef<string | null>;
  start: (event: PointerEvent, index: number) => void;
}

interface Press {
  id: number; index: number; x: number; y: number; px: number; py: number; timer: number;
  card: HTMLElement; slots: DOMRect[]; origin: DOMRect;
  ghost: HTMLElement | null; moved: boolean;
}

function moved<T>(list: readonly T[], from: number, to: number): T[] {
  const copy = [...list];
  copy.splice(to, 0, ...copy.splice(from, 1));
  return copy;
}

function copyOf(card: HTMLElement): Node {
  const copy = card.cloneNode(true) as HTMLElement;
  const drawn = card.querySelectorAll("canvas");
  copy.querySelectorAll("canvas").forEach((canvas, i) => canvas.getContext("2d")?.drawImage(drawn[i]!, 0, 0));
  copy.classList.remove("pulling");
  return copy;
}

function scrollerOf(list: HTMLElement): HTMLElement | null {
  let node = list.parentElement;
  while (node && !(node.scrollHeight > node.clientHeight && /auto|scroll/.test(getComputedStyle(node).overflowY))) node = node.parentElement;
  return node;
}

export function useHoldReorder<T>(options: Options<T>): HoldReorder<T> {
  const pulling = ref<number | null>(null);
  const from = ref<number | null>(null);
  const over = ref<number | null>(null);
  let press: Press | null = null;
  let frame = 0;

  const shown = computed(() =>
    from.value === null || over.value === null ? options.items() : moved(options.items(), from.value, over.value),
  );
  const heldKey = computed(() => {
    const item = from.value === null ? undefined : options.items()[from.value];
    return item === undefined ? null : options.key(item);
  });

  function cancel(): void {
    if (press) window.clearTimeout(press.timer);
    press?.ghost?.remove();
    cancelAnimationFrame(frame);
    press = null;
    pulling.value = from.value = over.value = null;
  }

  function start(event: PointerEvent, index: number): void {
    if (event.button !== 0 || !event.isPrimary || (event.target as Element).closest(CONTROLS)) return;
    cancel();
    pulling.value = index;
    press = {
      id: event.pointerId, index, x: event.clientX, y: event.clientY, px: event.clientX, py: event.clientY,
      card: event.currentTarget as HTMLElement, slots: [], origin: new DOMRect(), ghost: null, moved: false,
      timer: window.setTimeout(grab, HOLD_MS),
    };
  }

  function grab(): void {
    const list = press?.card.parentElement;
    if (!press || !list) return;
    // Measured once, relative to the list, so moving items and scrolling cannot change the target.
    press.origin = list.getBoundingClientRect();
    press.slots = [...list.children].map((item) => item.getBoundingClientRect());
    const box = press.slots[press.index]!;
    const ghost = document.createElement("ul");
    ghost.className = "hold-ghost";
    ghost.popover = "manual";
    ghost.setAttribute("aria-hidden", "true");
    Object.assign(ghost.style, { width: `${box.width}px`, height: `${box.height}px`, translate: `${box.left}px ${box.top - 8}px` });
    ghost.append(copyOf(press.card));
    list.parentElement!.append(ghost);
    // The top layer keeps the lifted copy above the dialog this list sits in.
    ghost.showPopover?.();
    press.ghost = ghost;
    pulling.value = null;
    from.value = press.index;
    frame = requestAnimationFrame(autoScroll);
  }

  function aim(): void {
    const list = press?.card.parentElement;
    if (!press || !list) return;
    const now = list.getBoundingClientRect();
    const x = press.px - now.left + press.origin.left;
    const y = press.py - now.top + press.origin.top;
    const hit = press.slots.findIndex((box) => x >= box.left - 9 && x <= box.right + 9 && y >= box.top - 11 && y <= box.bottom + 11);
    if (hit >= 0) over.value = hit;
  }

  /** Holding near the top or bottom edge scrolls the list. */
  function autoScroll(): void {
    const pane = press?.card.parentElement && scrollerOf(press.card.parentElement);
    if (press?.moved && pane) {
      const box = pane.getBoundingClientRect();
      const step = press.py < box.top + EDGE ? -8 : press.py > box.bottom - EDGE ? 8 : 0;
      if (step) { pane.scrollTop += step; aim(); }
    }
    frame = requestAnimationFrame(autoScroll);
  }

  function track(event: PointerEvent): void {
    if (press?.id !== event.pointerId) return;
    press.px = event.clientX;
    press.py = event.clientY;
    const dx = event.clientX - press.x;
    const dy = event.clientY - press.y;
    if (!press.ghost) {
      if (Math.hypot(dx, dy) > 8) cancel();
      return;
    }
    press.moved ||= Math.hypot(dx, dy) > 4;
    const box = press.slots[press.index]!;
    press.ghost.style.translate = `${box.left + dx}px ${box.top + dy - 8}px`;
    press.ghost.classList.toggle("moving", press.moved);
    aim();
  }

  function finish(event: PointerEvent): void {
    if (press?.id !== event.pointerId) return;
    const { index, moved } = press;
    const target = over.value;
    cancel();
    if (!moved) options.press?.(index);
    else if (target !== null) options.move(index, target);
  }

  function cancelPointer(event: PointerEvent): void {
    if (press?.id === event.pointerId) cancel();
  }

  /** Escape drops the item back; it must not also close the dialog. */
  function escape(event: KeyboardEvent): void {
    if (event.key !== "Escape" || from.value === null) return;
    event.preventDefault();
    event.stopPropagation();
    cancel();
  }

  /** A finger scrolls the list as usual until an item is held. */
  function holdStill(event: TouchEvent): void {
    if (from.value !== null) event.preventDefault();
  }

  const listeners: [string, EventListener, AddEventListenerOptions?][] = [
    ["pointermove", track as EventListener],
    ["pointerup", finish as EventListener],
    ["pointercancel", cancelPointer as EventListener],
    ["keydown", escape as EventListener, { capture: true }],
    ["touchmove", holdStill as EventListener, { passive: false }],
    ["blur", cancel],
    ["resize", cancel],
  ];
  onMounted(() => listeners.forEach(([name, run, opts]) => window.addEventListener(name, run, opts)));
  onBeforeUnmount(() => {
    cancel();
    listeners.forEach(([name, run, opts]) => window.removeEventListener(name, run, opts));
  });

  return { shown, pulling, heldKey, start };
}
