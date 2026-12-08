import { Bone, Object3D, Quaternion, Vector3 } from "three";
import { describe, expect, it } from "vitest";
import { seeded } from "../src/blink";
import { ConversationMotion, GESTURES, turnInAvatar, type ConversationFrame, type ConversationInput } from "../src/conversation";

const DT = 1 / 60;
const DEG = 180 / Math.PI;
const quiet: ConversationInput = { state: "idle", level: 0, youSpeaking: false };

/** Total turn of the head in the avatar's axes (chest + neck + head, small angles add). */
const total = (f: ConversationFrame, axis: 0 | 1 | 2) => (f.chest[axis] + f.neck[axis] + f.head[axis]) * DEG;

/** Speech-like level: syllables at about 4.5 a second with uneven loudness, a pause every 2.5 s. */
function voice(t: number, random: () => number, loud: number[]): number {
  if (t % 2.5 > 2.1) return 0;
  const syllable = Math.floor(t * 4.5);
  loud[syllable] ??= 0.04 + 0.12 * random();
  const phase = (t * 4.5) % 1;
  return loud[syllable] * Math.sin(Math.PI * phase) ** 2;
}

function run(motion: ConversationMotion, seconds: number, input: (t: number) => ConversationInput, from = 0) {
  const frames: ConversationFrame[] = [];
  for (let t = from; t < from + seconds; t += DT) frames.push(motion.step(DT, input(t)));
  return frames;
}

describe("ConversationMotion", () => {
  it("does nothing outside a call or while idle", () => {
    const motion = new ConversationMotion(seeded(1));
    for (const f of [...run(motion, 3, () => ({ ...quiet, state: null })), ...run(motion, 3, () => quiet)]) {
      for (const axis of [0, 1, 2] as const) expect(Math.abs(total(f, axis))).toBe(0);
      expect(Object.values(f.face).every((w) => w === 0)).toBe(true);
    }
  });

  it("beats on the stresses of the agent's voice, small and never wild", () => {
    const random = seeded(3), loud: number[] = [];
    const motion = new ConversationMotion(seeded(4));
    const frames = run(motion, 20, (t) => ({ state: "speaking", level: voice(t, random, loud), youSpeaking: false }));
    const perSecond = motion.beats / 20;
    // A stress or so per word, not every syllable (4.5 a second here) and not a metronome.
    expect(perSecond).toBeGreaterThan(1);
    expect(perSecond).toBeLessThan(3.2);
    const pitch = frames.map((f) => total(f, 0)), yaw = frames.map((f) => total(f, 1)), roll = frames.map((f) => total(f, 2));
    const range = (xs: number[]) => Math.max(...xs) - Math.min(...xs);
    expect(range(pitch)).toBeGreaterThan(2); // visible
    expect(Math.max(...pitch.map(Math.abs))).toBeLessThan(8); // not a bobbing head
    expect(Math.max(...yaw.map(Math.abs))).toBeLessThan(9);
    expect(Math.max(...roll.map(Math.abs))).toBeLessThan(6);
    expect(Math.max(...frames.map((f) => f.face.browInnerUp))).toBeGreaterThan(0.15);
  });

  it("settles within 1 s once the talking stops (PH3)", () => {
    const random = seeded(5), loud: number[] = [];
    const motion = new ConversationMotion(seeded(6));
    run(motion, 6, (t) => ({ state: "speaking", level: voice(t, random, loud), youSpeaking: false }));
    const after = run(motion, 2, () => quiet, 6);
    const at1s = after[Math.round(1 / DT)];
    for (const axis of [0, 1, 2] as const) expect(Math.abs(total(at1s, axis))).toBeLessThan(0.3);
    for (const spring of [motion.chest, motion.neck, motion.head]) {
      expect(Math.hypot(...spring.v) * DEG).toBeLessThan(2); // degrees a second: still to the eye
    }
  });

  it("nods once when the caller pauses, with a slight smile, and not on a cough", () => {
    const motion = new ConversationMotion(seeded(7));
    run(motion, 1, () => ({ ...quiet, state: "listening" }));
    const posture = total(motion.step(DT, { ...quiet, state: "listening" }), 0);
    run(motion, 0.3, () => ({ ...quiet, state: "listening", youSpeaking: true }), 1);
    run(motion, 1, () => ({ ...quiet, state: "listening" }), 1.3);
    expect(motion.nods).toBe(0); // 0.3 s is too short to answer
    run(motion, 2, () => ({ ...quiet, state: "listening", youSpeaking: true }), 2.3);
    const frames = run(motion, 1.5, () => ({ ...quiet, state: "listening" }), 4.3);
    expect(motion.nods).toBe(1);
    const peak = Math.max(...frames.map((f) => total(f, 0)));
    expect(peak - posture).toBeGreaterThan(1.5);
    expect(peak - posture).toBeLessThan(6);
    expect(Math.max(...frames.map((f) => f.face.mouthSmileLeft))).toBeGreaterThan(0.2);
  });

  it("nods slowly now and then while the caller talks on", () => {
    const motion = new ConversationMotion(seeded(8));
    run(motion, 20, () => ({ ...quiet, state: "listening", youSpeaking: true }));
    expect(motion.nods).toBeGreaterThanOrEqual(2);
    expect(motion.nods).toBeLessThanOrEqual(5);
  });

  it("glances up and aside while thinking, eyes first, then eases half back", () => {
    const motion = new ConversationMotion(() => 0.9); // side +1: the avatar's left
    const frames = run(motion, 3, () => ({ ...quiet, state: "thinking" }));
    const at = (s: number) => frames[Math.round(s / DT)];
    expect(at(0.2).face.eyeLookUpLeft).toBeGreaterThan(0.3);
    expect(at(0.2).face.eyeLookOutLeft).toBeGreaterThan(0.3);
    expect(at(0.2).face.eyeLookInLeft).toBe(0);
    expect(Math.abs(total(at(0.2), 1))).toBeLessThan(total(at(1.2), 1)); // head follows the eyes
    expect(total(at(1.2), 1)).toBeGreaterThan(3);
    expect(total(at(1.2), 0)).toBeLessThan(-1.5); // chin up
    expect(at(2.9).face.eyeLookUpLeft).toBeLessThan(0.3);
  });

  it("stays stable over long frames", () => {
    const random = seeded(9), loud: number[] = [];
    const motion = new ConversationMotion(seeded(10));
    for (let t = 0; t < 10; t += 0.5) {
      const f = motion.step(0.5, { state: "speaking", level: voice(t, random, loud), youSpeaking: false });
      for (const axis of [0, 1, 2] as const) {
        expect(Number.isFinite(total(f, axis))).toBe(true);
        expect(Math.abs(total(f, axis))).toBeLessThan(10);
      }
    }
  });
});

describe("gesture cues", () => {
  /** Cues with their times over a run of speech (one turn), after `before` seconds of other states. */
  function cues(motion: ConversationMotion, seconds: number, from = 0) {
    const random = seeded(21), loud: number[] = [];
    const out: { t: number; name: string }[] = [];
    for (let t = from; t < from + seconds; t += DT) {
      const f = motion.step(DT, { state: "speaking", level: voice(t, random, loud), youSpeaking: false });
      if (f.gesture) out.push({ t, name: f.gesture });
    }
    return out;
  }

  it("cues nothing while listening, thinking or idle", () => {
    const motion = new ConversationMotion(seeded(12));
    for (const state of ["listening", "thinking", "idle", null] as const) {
      for (const f of run(motion, 10, (t) => ({ state, level: 0.1 * Math.abs(Math.sin(t * 9)), youSpeaking: true }))) {
        expect(f.gesture).toBeNull();
      }
    }
  });

  it("opens the first reply with the welcome, then spaces the rest 6 to 11 s apart, never twice running", () => {
    const motion = new ConversationMotion(seeded(13));
    const got = cues(motion, 60);
    expect(got[0].name).toBe(GESTURES.welcome);
    expect(got[0].t).toBeGreaterThanOrEqual(0.6);
    expect(got[0].t).toBeLessThan(2.5); // on an early beat, while the greeting is still being said
    const gaps = got.slice(1).map((c, i) => c.t - got[i].t);
    for (const gap of gaps) {
      expect(gap).toBeGreaterThanOrEqual(6 - DT);
      expect(gap).toBeLessThan(13); // 11 s, then the next strong beat
    }
    expect(got.length).toBeGreaterThanOrEqual(5);
    for (let i = 1; i < got.length; i++) expect(got[i].name).not.toBe(got[i - 1].name);
    const used = new Set(got.map((c) => c.name));
    expect(used.has(GESTURES.indicateLeft) || used.has(GESTURES.indicateRight)).toBe(false);
    expect([...used].filter((n) => n === GESTURES.welcome)).toHaveLength(1);
    expect(got.filter((c) => c.name === GESTURES.welcome)).toHaveLength(1);
  });

  it("greets again in the next call, and can be turned off", () => {
    const motion = new ConversationMotion(seeded(14));
    cues(motion, 20);
    motion.step(DT, { state: null, level: 0, youSpeaking: false });
    expect(cues(motion, 20, 30)[0].name).toBe(GESTURES.welcome);
    expect(cues(new ConversationMotion(seeded(15), { gestures: false }), 30)).toHaveLength(0);
  });
});

describe("expression under the conversation", () => {
  it("keeps the eyes but drops the smile while speaking, and adds to the listening smile without passing 1", () => {
    const random = seeded(31), loud: number[] = [];
    const motion = new ConversationMotion(seeded(32));
    motion.setExpression("warm", 1);
    const speaking = run(motion, 3, (t) => ({ state: "speaking", level: voice(t, random, loud), youSpeaking: false })).at(-1)!;
    expect(speaking.face.eyeSquintLeft).toBeCloseTo(0.5, 2);
    expect(speaking.face.mouthSmileLeft).toBeLessThan(0.05);
    const listening = run(motion, 3, () => ({ ...quiet, state: "listening" }), 3).at(-1)!;
    expect(listening.face.mouthSmileLeft).toBeGreaterThan(0.6); // the preset's 0.6 plus the listening smile
    for (const value of Object.values(listening.face)) expect(value).toBeLessThanOrEqual(1);
  });
});

describe("turnInAvatar", () => {
  it("turns about the avatar's axis whatever the parent's rotation", () => {
    const avatar = new Object3D();
    avatar.quaternion.setFromAxisAngle(new Vector3(0, 1, 0), 0.7); // the page turned the avatar
    const parent = new Bone();
    parent.quaternion.setFromAxisAngle(new Vector3(1, 1, 0).normalize(), 1.1);
    const bone = new Bone();
    bone.quaternion.setFromAxisAngle(new Vector3(0, 0, 1), -0.4);
    avatar.add(parent);
    parent.add(bone);
    avatar.updateMatrixWorld(true);
    const inAvatar = (b: Bone) => {
      const q = new Quaternion(), r = new Quaternion();
      b.getWorldQuaternion(q);
      avatar.getWorldQuaternion(r);
      return q.premultiply(r.invert());
    };
    const before = inAvatar(bone);
    turnInAvatar(bone, avatar, 0.1, 0, 0);
    avatar.updateMatrixWorld(true);
    const expected = before.clone().premultiply(new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), 0.1));
    expect(inAvatar(bone).angleTo(expected)).toBeLessThan(1e-6);
  });
});
