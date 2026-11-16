/**
 * The player's blink layer (B4). Blinks are live, not in the clips, so they also run over
 * gestures and listening clips. Timing matches the MO-IDLE keys (make_idle.py): a gap of 2 to 6 s
 * between blinks, never evenly spaced (about 17 a minute at rest, Bentivoglio et al. 1997), the
 * lid closing faster than it opens.
 */
export interface BlinkTiming {
  /** Seconds between the starts of two blinks, smallest and largest. */
  gap: [number, number];
  /** Seconds to close and to open. */
  close: number;
  open: number;
}

export const REST_BLINK: BlinkTiming = { gap: [2, 6], close: 2 / 30, open: 3 / 30 };

/** A small seeded random source, so a test or a recording repeats. */
export function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export class Blinker {
  private next: number;
  private last = -Infinity;

  constructor(private readonly timing: BlinkTiming = REST_BLINK, private readonly random: () => number = Math.random, start = 0) {
    this.next = start + this.gap() / 2;
  }

  private gap(): number {
    const [low, high] = this.timing.gap;
    return low + (high - low) * this.random();
  }

  /** Lid closure at `seconds`, 0 open to 1 shut. Call with a time that only moves forward. */
  weight(seconds: number): number {
    while (seconds >= this.next) {
      this.last = this.next;
      this.next += this.gap();
    }
    const into = seconds - this.last;
    const { close, open } = this.timing;
    if (into < close) return into / close;
    if (into < close + open) return 1 - (into - close) / open;
    return 0;
  }
}
