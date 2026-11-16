import { describe, expect, it } from "vitest";
import { Blinker, REST_BLINK, seeded } from "../src/blink";

/** Blink start times over `seconds`, sampled at 1 ms. */
function starts(blinker: Blinker, seconds: number): number[] {
  const found: number[] = [];
  let before = 0;
  for (let ms = 0; ms <= seconds * 1000; ms += 1) {
    const now = blinker.weight(ms / 1000);
    if (now > 0 && before === 0) found.push(ms / 1000);
    before = now;
  }
  return found;
}

describe("Blinker", () => {
  it("keeps every gap between 2 and 6 seconds", () => {
    const at = starts(new Blinker(REST_BLINK, seeded(7)), 300);
    const gaps = at.slice(1).map((t, i) => t - at[i]);
    expect(gaps.length).toBeGreaterThan(50);
    for (const gap of gaps) {
      expect(gap).toBeGreaterThanOrEqual(2 - 0.002);
      expect(gap).toBeLessThanOrEqual(6 + 0.002);
    }
  });

  it("blinks about 15 times a minute and never at an even rhythm", () => {
    const at = starts(new Blinker(REST_BLINK, seeded(11)), 600);
    const perMinute = (at.length * 60) / 600;
    expect(perMinute).toBeGreaterThan(12);
    expect(perMinute).toBeLessThan(20);
    const gaps = at.slice(1).map((t, i) => t - at[i]);
    const mean = gaps.reduce((a, b) => a + b, 0) / gaps.length;
    const spread = Math.sqrt(gaps.reduce((a, g) => a + (g - mean) ** 2, 0) / gaps.length);
    expect(spread).toBeGreaterThan(0.8);
  });

  it("closes in 2 frames and opens in 3", () => {
    const blinker = new Blinker(REST_BLINK, () => 0.5);
    const first = 2; // half of a 4 s gap
    expect(blinker.weight(first - 0.001)).toBe(0);
    expect(blinker.weight(first + 1 / 30)).toBeCloseTo(0.5, 5);
    expect(blinker.weight(first + 2 / 30)).toBeCloseTo(1, 5);
    expect(blinker.weight(first + 3.5 / 30)).toBeCloseTo(0.5, 5);
    expect(blinker.weight(first + 5 / 30 + 0.001)).toBe(0);
  });

  it("repeats with the same seed", () => {
    expect(starts(new Blinker(REST_BLINK, seeded(3)), 60)).toEqual(starts(new Blinker(REST_BLINK, seeded(3)), 60));
  });
});
