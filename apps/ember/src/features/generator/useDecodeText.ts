import { onScopeDispose, ref, watch, type Ref } from "vue";
import { alphabetFor, isDigitTool, type SecretTool } from "./secretTools";

const DECODE_MS = 900;
const DECODE_TICK_MS = 40;
const IDLE_TICK_MS = 120;

export interface Glyph {
  char: string;
  done: boolean;
}

const randomGlyph = (alphabet: string): string => alphabet[Math.floor(Math.random() * alphabet.length)]!;

/**
 * The moving characters of a value panel: they flicker while it waits for its
 * first value, then a new value decodes left to right. The glyphs are random,
 * never taken from the secret.
 */
export function useDecodeText(tool: Ref<SecretTool | undefined>, waiting: Ref<boolean>, skip: Ref<boolean>) {
  const idle = ref<string[]>([]);
  const decoding = ref<Glyph[]>([]);
  /** True once a decode ends, so the panel can mark the moment. */
  const sealed = ref(false);
  let timer: ReturnType<typeof setInterval> | undefined;

  function stop(): void {
    clearInterval(timer);
    decoding.value = [];
    sealed.value = false;
  }

  /** `target` is the text the panel shows at rest, so spaces keep their places. */
  function decode(which: SecretTool, target: string): void {
    stop();
    const alphabet = alphabetFor(which);
    const chars = [...target];
    const started = performance.now();
    const tick = (): void => {
      const locked = Math.floor(((performance.now() - started) / DECODE_MS) * chars.length);
      if (locked >= chars.length) {
        stop();
        sealed.value = true;
        return;
      }
      decoding.value = chars.map((char, at) => at < locked || char === " "
        ? { char, done: true }
        : { char: randomGlyph(alphabet), done: false });
    };
    tick();
    timer = setInterval(tick, DECODE_TICK_MS);
  }

  watch([tool, waiting, skip], ([which, isWaiting, isSkipped], _, onCleanup) => {
    idle.value = [];
    if (!which || !isWaiting) return;
    const alphabet = alphabetFor(which);
    const length = isDigitTool(which) ? 6 : 16;
    idle.value = Array.from({ length }, () => randomGlyph(alphabet));
    if (isSkipped) return;
    const flicker = setInterval(() => { idle.value[Math.floor(Math.random() * length)] = randomGlyph(alphabet); }, IDLE_TICK_MS);
    onCleanup(() => clearInterval(flicker));
  }, { immediate: true });

  onScopeDispose(stop);

  return { idle, decoding, sealed, decode, stop };
}
