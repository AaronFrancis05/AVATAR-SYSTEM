import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { seeded } from "../src/blink";
import { ConversationMotion, type ConversationFrame, type ConversationInput } from "../src/conversation";
import { LISTENING, sampleFace, type ListeningFace } from "../src/listening";

const MASTER = fileURLToPath(new URL("../../../assets/motion/master/listening.face.json", import.meta.url));
const WEB = fileURLToPath(new URL("../../../../apps/web/public/avatars/AV-01/listening.face.json", import.meta.url));
const FACE = JSON.parse(readFileSync(MASTER, "utf-8")) as ListeningFace;
const DT = 1 / 60;
const quiet: ConversationInput = { state: "idle", level: 0, youSpeaking: false };

/** Step, collecting listening cues; a cued clip "starts" at once, as a free player would. */
function run(motion: ConversationMotion, seconds: number, input: (t: number) => ConversationInput, from = 0) {
  const cues: { t: number; name: string }[] = [];
  const frames: ConversationFrame[] = [];
  for (let t = from; t < from + seconds; t += DT) {
    const f = motion.step(DT, input(t));
    frames.push(f);
    if (f.listen) {
      cues.push({ t, name: f.listen });
      motion.listeningStarted(f.listen);
    }
  }
  return { cues, frames };
}

function withClips(seed: number) {
  const motion = new ConversationMotion(seeded(seed));
  motion.setListening(true, FACE);
  return motion;
}

describe("listening.face.json", () => {
  it("has all six clips, and the web app serves the same file", () => {
    expect(Object.keys(FACE.clips).sort()).toEqual(Object.values(LISTENING).sort());
    expect(FACE.fps).toBe(30);
    expect(readFileSync(WEB, "utf-8")).toBe(readFileSync(MASTER, "utf-8"));
  });

  it("samples between frames, ends with the clip, and has nothing for head-only clips", () => {
    const press = FACE.clips[LISTENING.mmHm].mouthPressLeft;
    expect(sampleFace(FACE, LISTENING.mmHm, 0.5)!.mouthPressLeft).toBeCloseTo(press[15], 6);
    expect(sampleFace(FACE, LISTENING.mmHm, (press.length + 1) / 30)).toBeNull();
    expect(sampleFace(FACE, LISTENING.nod, 0.2)).toBeNull();
  });
});

describe("listening clips on live timing", () => {
  it("answers a caller's pause with mm-hm, then a double nod, and no spring nod", () => {
    const motion = withClips(41);
    const pause = (from: number) => [
      ...run(motion, 2, () => ({ ...quiet, state: "listening", youSpeaking: true }), from).cues,
      ...run(motion, 1.5, () => ({ ...quiet, state: "listening" }), from + 2).cues,
    ];
    expect(pause(0).map((c) => c.name)).toEqual([LISTENING.mmHm]);
    expect(pause(3.5).map((c) => c.name)).toEqual([LISTENING.nod]);
    expect(Math.hypot(...motion.head.v)).toBeLessThan(0.05); // no spring kick on top
  });

  it("nods slowly, then tilts, while the caller talks on", () => {
    const motion = withClips(42);
    const { cues } = run(motion, 20, () => ({ ...quiet, state: "listening", youSpeaking: true }));
    expect(cues.length).toBeGreaterThanOrEqual(2);
    expect(cues[0].name).toBe(LISTENING.slowNod);
    expect(cues[1].name).toBe(LISTENING.tilt);
  });

  it("glances when thinking starts, with the clip's eyes and none of the procedural glance", () => {
    const motion = withClips(43);
    const { cues, frames } = run(motion, 1.0, () => ({ ...quiet, state: "thinking" }));
    expect(cues.map((c) => c.name)).toEqual([LISTENING.thinkingGlance]);
    const at = frames[Math.round(0.5 / DT)];
    expect(at.face.eyeLookUpLeft).toBeGreaterThan(0.3); // from the clip's curves
    expect(at.face.eyeLookOutLeft ?? 0).toBe(0); // the procedural glance would look the other way half the time
  });

  it("smiles on handing the turn back the first time and every third after", () => {
    const motion = withClips(44);
    const smiles: number[] = [];
    for (let turn = 0; turn < 7; turn++) {
      run(motion, 1, () => ({ state: "speaking", level: 0.05, youSpeaking: false }), turn * 3);
      const { cues } = run(motion, 0.2, () => ({ ...quiet, state: "listening" }), turn * 3 + 1);
      if (cues.some((c) => c.name === LISTENING.warmSmile)) smiles.push(turn);
    }
    expect(smiles).toEqual([0, 3, 6]);
  });

  it("drops a clip's mouth keys when speech starts, and keeps its eyes", () => {
    const motion = withClips(45);
    run(motion, 0.1, () => ({ ...quiet, state: "listening" }));
    motion.listeningStarted(LISTENING.warmSmile);
    const silent = run(motion, 0.9, () => ({ ...quiet, state: "listening" }), 0.1).frames.at(-1)!;
    expect(silent.face.mouthSmileLeft).toBeGreaterThan(0.4);
    const speaking = run(motion, 0.2, () => ({ state: "speaking", level: 0.05, youSpeaking: false }), 1).frames.at(-1)!;
    expect(speaking.face.mouthSmileLeft).toBeLessThan(0.05);
    expect(speaking.face.eyeSquintLeft).toBeGreaterThan(0.1);
  });

  it("keeps the procedural nods when the avatar has no clips", () => {
    const motion = new ConversationMotion(seeded(46));
    const a = run(motion, 2, () => ({ ...quiet, state: "listening", youSpeaking: true }));
    const b = run(motion, 1.5, () => ({ ...quiet, state: "listening" }), 2);
    expect([...a.cues, ...b.cues]).toHaveLength(0);
    expect(motion.nods).toBe(1);
  });
});
