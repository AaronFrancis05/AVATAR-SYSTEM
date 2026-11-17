import type { VisemeChunk } from "@avatar/protocol";
import { describe, expect, it } from "vitest";
import { LiveVisemes } from "../src/lipsync";

const FPS = 30;

/** A chunk whose `name` weight is `value` on every frame. */
function chunk(utt: string, seq: number, start: number, seconds: number, name: VisemeChunk["names"][number], value: number, last = false): VisemeChunk {
  return {
    v: 1, type: "visemes", utt, seq, start, fps: FPS, names: [name],
    w: Array.from({ length: Math.round(seconds * FPS) }, () => [value]), src: "text", last,
  };
}

/** Runs the clock at 60 fps from `from` to `to`, with audio at `level(t)`; returns weights at `to`. */
function run(lv: LiveVisemes, from: number, to: number, level: (t: number) => number): Record<string, number> {
  let w: Record<string, number> = {};
  for (let t = from; t <= to + 1e-9; t += 1 / 60) {
    lv.audio(level(t), t);
    w = lv.weights(t);
  }
  return w;
}

const speech = (start: number, end: number) => (t: number) => (t >= start && t < end ? 0.1 : 0);

describe("LiveVisemes", () => {
  it("waits for the audio onset when a chunk comes first", () => {
    const lv = new LiveVisemes();
    run(lv, 0, 1, () => 0);
    lv.receive(chunk("r1", 0, 0, 2, "oh", 80, true), 1);
    expect(lv.anchor).toBeNull();
    const w = run(lv, 1, 2, speech(1.5, 3.5));
    expect(lv.anchor).toBeCloseTo(1.5, 1);
    expect(w.oh).toBeCloseTo(0.8, 2);
  });

  it("opens the jaw from the level until a late chunk arrives, then follows it", () => {
    const lv = new LiveVisemes();
    const level = speech(1, 4);
    const before = run(lv, 0, 1.4, level);
    expect(before.aa).toBeGreaterThan(0.1); // fallback while nothing covers the moment
    lv.receive(chunk("r1", 0, 0, 3, "E", 60, true), 1.4);
    expect(lv.anchor).toBeCloseTo(1, 1); // the onset before the chunk, not the arrival
    const after = run(lv, 1.4, 1.8, level);
    expect(after.E).toBeCloseTo(0.6, 2);
    expect(after.aa ?? 0).toBeLessThan(0.01);
    expect(lv.reports).toHaveLength(0);
  });

  it("keeps one anchor across a pause inside a reply", () => {
    const lv = new LiveVisemes();
    const level = (t: number) => (t >= 1 && t < 2) || (t >= 2.4 && t < 4) ? 0.1 : 0;
    run(lv, 0, 1.2, level);
    lv.receive(chunk("r1", 0, 0, 1.4, "aa", 50), 1.2);
    run(lv, 1.2, 2.3, level);
    lv.receive(chunk("r1", 1, 1.4, 1.6, "ou", 70, true), 2.3);
    const w = run(lv, 2.3, 2.9, level);
    expect(lv.anchor).toBeCloseTo(1, 1);
    expect(w.ou).toBeCloseTo(0.7, 2); // 2.9 s is 1.9 s into the reply: the second chunk
  });

  it("closes the mouth when the audio stops, whatever the timeline says", () => {
    const lv = new LiveVisemes();
    const level = speech(1, 2); // cut off at 2 s; the timeline runs to 5 s
    run(lv, 0, 1.1, level);
    lv.receive(chunk("r1", 0, 0, 4, "aa", 90), 1.1);
    const w = run(lv, 1.1, 2.5, level);
    expect(w.aa ?? 0).toBe(0);
  });

  it("anchors the next reply at its own onset after an interruption", () => {
    const lv = new LiveVisemes();
    run(lv, 0, 1.1, speech(1, 2));
    lv.receive(chunk("r1", 0, 0, 4, "aa", 90), 1.1);
    const level = (t: number) => (t >= 1 && t < 2) || t >= 4 ? 0.1 : 0;
    run(lv, 1.1, 4.3, level);
    lv.receive(chunk("r2", 0, 0, 2, "ih", 40, true), 4.3);
    const w = run(lv, 4.3, 4.6, level);
    expect(lv.anchor).toBeCloseTo(4, 1);
    expect(w.ih).toBeCloseTo(0.4, 2);
    expect(lv.reports.map((r) => r.utt)).toEqual(["r1"]);
  });

  it("reports each chunk's lead once the reply ends", () => {
    const lv = new LiveVisemes();
    const level = speech(1, 3);
    run(lv, 0, 1.3, level);
    lv.receive(chunk("r1", 0, 0, 1, "aa", 50), 1.3); // due at 1.0: 300 ms late
    lv.receive(chunk("r1", 1, 1, 1, "aa", 50, true), 1.4); // due at 2.0: 600 ms early
    run(lv, 1.4, 3.5, level);
    expect(lv.reports).toEqual([{ utt: "r1", leads: [-300, 600] }]);
  });
});
