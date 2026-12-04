export const PICKER_ANIMALS = ["🐇", "🐢", "🦊", "🐕", "🐈", "🐎", "🐘", "🦌", "🐖", "🐿️", "🦔", "🦆"];

export function pickerColor(index: number, count: number): string {
  const slot = index % 8;
  return `var(--picker-color-${slot === 0 && index > 0 && index === count - 1 ? 1 : slot})`;
}

export function pausePicker(ms: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, ms));
}

export async function movePickerCard(card: HTMLElement, transforms: string[], duration: number, easing = "ease-in-out"): Promise<void> {
  if (!card.animate) return;
  const motion = card.animate(transforms.map(transform => ({ transform })), { duration, easing, fill: "forwards" });
  try {
    await motion.finished;
  } finally {
    motion.cancel();
  }
}

export async function racePicker(
  racers: HTMLElement[], picked: number[], onFinish: (rank: number) => void, positions: number[],
): Promise<void> {
  const ranks = new Map(picked.map((index, rank) => [index, rank]));
  const others = racers.map((_, index) => index).filter(index => !ranks.has(index));
  const firstOut = others[Math.floor(Math.random() * others.length)] ?? picked[1];
  const stragglers = new Set(others.filter(index => index !== firstOut).slice(-Math.floor(racers.length / 3)));
  const paths = [
    [0, 0, .035, .16, .39, .65, .83, .93, 1],
    [0, .16, .34, .53, .65, .74, .83, .92, 1],
    [0, .035, .13, .36, .54, .70, .86, .96, 1],
    [0, .02, .12, .23, .32, .4, .47, .53, .62],
  ];
  const offsets = [0, .095, .22, .37, .53, .68, .82, .9, 1];
  await Promise.all(racers.map(async (racer, index) => {
    const rank = ranks.get(index);
    const profile = rank === 0 ? 0 : index === firstOut ? 1 : racers.length >= 7 && stragglers.has(index) ? 3 : 2;
    const variation = rank !== undefined ? 1 : profile === 1 ? .98 : .77 + Math.random() * .21;
    const arrival = rank === undefined ? 1 : picked.length === 1 ? .9 : .76 + .24 * rank / (picked.length - 1);
    const path = paths[profile];
    positions[index] = path[path.length - 1] * variation * 100;
    const motion = racer.animate?.(path.map((position, step) => ({
      offset: offsets[step], transform: `translateX(${position * variation * 100}%)`, easing: "cubic-bezier(.36,.30,.64,.70)",
    })), { duration: 8500 * arrival, fill: "forwards" });
    const animal = racer.querySelector<HTMLElement>(".picker-animal");
    const stride = animal?.animate?.([
      { translate: "0 0" }, { translate: "0 -6px" }, { translate: "0 0" },
    ], { duration: [250, 345, 280][index % 3], delay: profile === 0 ? 400 : profile === 2 ? 195 : 0, iterations: Infinity });
    try {
      await motion?.finished;
    } finally {
      stride?.cancel();
    }
    if (rank !== undefined) onFinish(rank);
  }));
}
