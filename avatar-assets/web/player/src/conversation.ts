import { Quaternion, Euler, type Bone, type Object3D } from "three";
import type { AvatarHandle } from "./AvatarPlayer";
import { ExpressionLayer, type ExpressionName } from "./expressions";
import { isMouthKey, LISTENING, sampleFace, type ListeningFace } from "./listening";

/**
 * Conversational body motion for live talk (FR-RTS-05 idle and listening motion, plan M2 and PH3).
 * Layers on the idle clip, under the visemes and blinks:
 *
 * - speaking: the head and chest take a small kick on each stress in the agent's voice (a rise in
 *   its level), with slow drift and a brow lift on the strongest beats;
 * - listening: a lean in and a held head tilt, and a nod with a slight smile when the caller pauses
 *   (backchannel), plus a slow nod now and then while they talk on;
 * - thinking: a glance up and to one side, eyes then head, that eases half back after a moment.
 *
 * The motion is physical rather than keyed: chest, neck and head each follow their target through
 * a damped spring, beats are velocity kicks, and the head lags the chest. Springs settle within
 * 1 s of motion stopping (PH3's bar). Live listening clips (M2) are made here instead of keyframed
 * in Blender: they have to react to the caller's pauses and the agent's voice, which a fixed clip
 * cannot.
 *
 * Gestures (M3, gestures.motion.glb) are cued here and played by the player: only while speaking, on
 * a strong beat at least `gestureAfter` into the turn and `gestureGap` after the last one. The first
 * reply of a call gets the welcome; after that open palms and explain take turns. The two indicating
 * gestures point somewhere, so they are never cued at random: call playGesture for them.
 *
 * Listening clips (M2, listening.ts): when the avatar has them, its moments are played as authored
 * clips instead of spring kicks: mm-hm or a double nod when the caller pauses, a slow nod or the
 * tilt with raised brows while they talk on, the thinking glance when the agent starts thinking,
 * and a warm smile when it hands the turn back (the first time and every third after). The
 * springs still add the follow-through. Without clips the procedural nods and glance stand in.
 *
 * An expression preset (M4, expressions.ts) sits under all of this: setExpression(name, strength).
 * Its brows and eyes stay on while speaking; its smile or press only while the avatar is silent.
 * Where it and this layer use the same face key the two add, capped at 1.
 *
 * Angles are radians in the avatar's own axes (x right, y up, z towards the viewer): +x pitches
 * the head forward (a nod down), +y turns it to the avatar's left, +z rolls it to her right.
 */

export type ConversationState = "initializing" | "idle" | "listening" | "thinking" | "speaking";

export interface ConversationInput {
  /** The agent's state (LiveKit `lk.agent.state`); null outside a call. */
  state: ConversationState | null;
  /** RMS level of the agent's audio now (0 to 1). */
  level: number;
  /** Whether the caller is speaking now. */
  youSpeaking: boolean;
}

type Vec = [number, number, number];

export interface ConversationFrame {
  /** A gesture to start now (a clip name), or null. */
  gesture: string | null;
  /** A listening clip to start now (MO-LIS-*), or null. */
  listen: string | null;
  chest: Vec;
  neck: Vec;
  head: Vec;
  /** Face keys this layer sets (brows, eyes, eye look, smile, expression); visemes and blinks stay on top. */
  face: Record<string, number>;
}

export const FACE_KEYS = [
  "browInnerUp", "browOuterUpLeft", "browOuterUpRight", "mouthSmileLeft", "mouthSmileRight",
  "eyeLookUpLeft", "eyeLookUpRight", "eyeLookOutLeft", "eyeLookInRight", "eyeLookInLeft", "eyeLookOutRight",
] as const;
type FaceKey = (typeof FACE_KEYS)[number];

const DEG = Math.PI / 180;

/** The M3 placeholder gestures (make_gestures.py), by what they do. */
export const GESTURES = {
  openPalms: "MO-GES-01-placeholder",
  indicateRight: "MO-GES-02-placeholder",
  indicateLeft: "MO-GES-03-placeholder",
  explain: "MO-GES-04-placeholder",
  welcome: "MO-GES-05-placeholder",
} as const;

/** One damped spring per axis. `hz` is the natural frequency, `zeta` the damping ratio. */
export class Spring3 {
  readonly x: Vec = [0, 0, 0];
  readonly v: Vec = [0, 0, 0];
  readonly target: Vec = [0, 0, 0];
  /** Acceleration on the last step, for the next link in the chain to lag behind. */
  readonly a: Vec = [0, 0, 0];
  private readonly k: number;
  private readonly c: number;

  constructor(hz: number, zeta: number) {
    const w = 2 * Math.PI * hz;
    this.k = w * w;
    this.c = 2 * zeta * w;
  }

  kick(dv: Vec): void {
    for (let i = 0; i < 3; i++) this.v[i] += dv[i];
  }

  /** Semi-implicit Euler, stable for dt well under 1/w; callers substep. `push` adds acceleration. */
  step(dt: number, push: Vec = [0, 0, 0]): void {
    for (let i = 0; i < 3; i++) {
      const a = this.k * (this.target[i] - this.x[i]) - this.c * this.v[i] + push[i];
      this.a[i] = a;
      this.v[i] += a * dt;
      this.x[i] += this.v[i] * dt;
    }
  }
}

/** Sum of two slow sines with uneven periods: smooth drift that does not repeat for minutes. */
function drift(t: number, a: number, b: number): number {
  return 0.6 * Math.sin(t * a) + 0.4 * Math.sin(t * b + 1.7);
}

export interface ConversationOptions {
  /** Level that counts as voice (LiveVisemes uses 0.01). */
  speechLevel?: number;
  /** A beat is a fast level this many times the slow level. */
  beatRatio?: number;
  /** Least seconds between beats. */
  beatGap?: number;
  /** Seconds of caller speech before a pause earns a nod. */
  nodAfter?: number;
  /** Least and most seconds between the starts of two cued gestures (picked at random between). */
  gestureGap?: [number, number];
  /** Seconds into a speaking turn before a gesture can start. */
  gestureAfter?: number;
  /** Cue gestures at all (off: head, chest and face only). */
  gestures?: boolean;
  /** The expression preset to start from (default neutral); setExpression changes it later. */
  expression?: { name: ExpressionName; strength: number };
}

/** The live talk page and widget's resting expression (Aaron's call, 2026-12-08). */
export const DEFAULT_EXPRESSION: { name: ExpressionName; strength: number } = { name: "warm", strength: 0.5 };

export class ConversationMotion {
  readonly chest = new Spring3(1.4, 0.65);
  readonly neck = new Spring3(2.0, 0.6);
  readonly head = new Spring3(2.6, 0.55);
  private readonly face: Record<FaceKey, number> = Object.fromEntries(FACE_KEYS.map((k) => [k, 0])) as Record<FaceKey, number>;
  private readonly o: Required<Omit<ConversationOptions, "expression">>;
  private t = 0;
  private last: number | null = null;
  private state: ConversationState | null = null;
  private since = 0;
  /** Level followers for beat detection. */
  private fast = 0;
  private slow = 0;
  private lastBeat = -Infinity;
  private brow = 0;
  private smile = 0;
  private tilt = 1;
  private side = 1;
  /** Posture the springs aim at, eased so a change of state turns the head smoothly. */
  private readonly posture = { chest: [0, 0, 0] as Vec, head: [0, 0, 0] as Vec };
  private youFor = 0;
  private youWas = false;
  private nextNod = 0;
  private pendingNod: number | null = null;
  /** Beats so far, for tests and tuning. */
  beats = 0;
  nods = 0;
  /** Speaking turns so far in this call, and the cue for this step. */
  private turns = 0;
  private cue: string | null = null;
  private nextGesture = 0;
  private lastGesture: string | null = null;
  /** Listening clips: whether the avatar has them, their face curves, this step's cue, the one playing. */
  private clips = false;
  private listenFace: ListeningFace | null = null;
  private listenCue: string | null = null;
  private faceClip: { name: string; start: number } | null = null;
  private mouthGate = 1;
  private backchannels = 0;
  private talkOns = 0;
  private handbacks = 0;

  constructor(private readonly random: () => number = Math.random, options: ConversationOptions = {}) {
    this.o = { speechLevel: 0.01, beatRatio: 1.5, beatGap: 0.32, nodAfter: 0.8, gestureGap: [6, 11], gestureAfter: 0.6,
      gestures: true, ...options };
    if (options.expression) this.expression.set(options.expression.name, options.expression.strength);
  }

  private enter(state: ConversationState | null): void {
    const before = this.state;
    this.state = state;
    if (this.clips && state === "thinking") this.listenCue = LISTENING.thinkingGlance;
    if (this.clips && state === "listening" && before === "speaking" && this.handbacks++ % 3 === 0) {
      this.listenCue = LISTENING.warmSmile;
    }
    this.since = 0;
    if (state === "listening") this.tilt = this.random() < 0.5 ? -1 : 1;
    if (state === "thinking") this.side = this.random() < 0.5 ? -1 : 1;
    if (state === "speaking") this.turns += 1;
    if (state === null) { // the call ended; the next one greets again
      this.turns = 0;
      this.lastGesture = null;
      this.nextGesture = 0;
      this.handbacks = 0;
      this.faceClip = null;
    }
  }

  /**
   * Whether the avatar has listening clips, and their face curves. drive() sets this from the
   * avatar every frame; call it yourself only when stepping without an avatar (tests).
   */
  setListening(available: boolean, face: ListeningFace | null = null): void {
    this.clips = available;
    this.listenFace = face;
  }

  /** A listening clip's head turn has started: play its face curves from now. */
  listeningStarted(name: string): void {
    this.faceClip = { name, start: this.t };
  }

  /** A backchannel moment: a clip when the avatar has them, a spring nod otherwise. */
  private backchannel(kind: "pause" | "on"): void {
    if (this.clips) {
      const name = kind === "pause"
        ? (this.backchannels++ % 2 === 0 ? LISTENING.mmHm : LISTENING.nod)
        : (this.talkOns++ % 2 === 0 ? LISTENING.slowNod : LISTENING.tilt);
      if (this.listenCue === null) this.listenCue = name;
      if (name !== LISTENING.tilt) this.nods += 1;
    } else if (kind === "pause") {
      this.nod(1);
      this.pendingNod = this.t + 0.38;
    } else {
      this.nod(0.6);
    }
  }

  /** Pick a gesture for a strong beat now, or none. */
  private gesture(): string | null {
    if (!this.o.gestures || this.since < this.o.gestureAfter || this.t < this.nextGesture) return null;
    const name = this.turns === 1 && this.lastGesture === null ? GESTURES.welcome
      : this.lastGesture === GESTURES.openPalms ? GESTURES.explain : GESTURES.openPalms;
    const [low, high] = this.o.gestureGap;
    this.nextGesture = this.t + low + (high - low) * this.random();
    this.lastGesture = name;
    return name;
  }

  private nod(size = 1): void {
    this.head.kick([2.0 * size, 0, 0]);
    this.neck.kick([0.6 * size, 0, 0]);
    this.smile = Math.max(this.smile, 0.9);
    this.nods += 1;
  }

  /** The expression preset under the conversation's own motion (M4). */
  readonly expression = new ExpressionLayer();

  /** Ease to an expression preset at a strength from 0 to 1 ("neutral" fades the last one out). */
  setExpression(name: ExpressionName, strength = 1): void {
    this.expression.set(name, strength);
  }

  /** Advance by `dt` seconds. Pure: no three.js objects. */
  step(dt: number, input: ConversationInput): ConversationFrame {
    this.cue = null;
    this.listenCue = null;
    if (input.state !== this.state) this.enter(input.state);
    // Substeps keep the stiffest spring stable when a frame is long (a tab coming back, 20 fps).
    const n = Math.max(1, Math.ceil(dt / (1 / 120)));
    const h = Math.min(dt, 0.25) / n;
    for (let i = 0; i < n; i++) this.tick(h, input);
    // Speaking for the mouth rule: the agent says so, or its voice is audible (the state can lag it).
    const speaking = input.state === "speaking" || input.level > this.o.speechLevel;
    const frame = this.frame();
    const add = (key: string, value: number) => { frame.face[key] = Math.min(1, (frame.face[key] ?? 0) + value); };
    for (const [key, value] of Object.entries(this.expression.step(Math.min(dt, 0.25), speaking))) add(key, value);
    // A listening clip's face: its mouth keys close off fast when speech starts (visemes win).
    this.mouthGate += ((speaking ? 0 : 1) - this.mouthGate) * Math.min(1, Math.min(dt, 0.25) / (speaking ? 0.06 : 0.3));
    if (this.faceClip && this.listenFace) {
      const weights = sampleFace(this.listenFace, this.faceClip.name, this.t - this.faceClip.start);
      if (weights) for (const [key, value] of Object.entries(weights)) add(key, isMouthKey(key) ? value * this.mouthGate : value);
      else this.faceClip = null;
    }
    return frame;
  }

  private tick(dt: number, input: ConversationInput): void {
    this.t += dt;
    this.since += dt;
    const { state } = input;
    const speaking = state === "speaking";
    const listening = state === "listening";
    const thinking = state === "thinking";

    // Beats: the level rising well above its recent average, while there is voice.
    const level = speaking ? input.level : 0;
    this.fast += (level - this.fast) * Math.min(1, dt / 0.03);
    this.slow += (level - this.slow) * Math.min(1, dt / 0.35);
    if (speaking && this.fast > this.o.speechLevel * 2 && this.fast > this.slow * this.o.beatRatio
      && this.t - this.lastBeat > this.o.beatGap) {
      const strength = Math.min(1, (this.fast / Math.max(this.slow, 1e-4) - this.o.beatRatio) / 1.5 + 0.35);
      const turn = (this.random() - 0.5) * 1.2;
      this.head.kick([1.3 * strength, turn * strength, (this.random() - 0.5) * 0.5 * strength]);
      this.chest.kick([0.25 * strength, turn * 0.3 * strength, 0]);
      if (strength > 0.7) this.brow = Math.max(this.brow, strength);
      // The welcome takes the first beat it can, while the greeting is still being said.
      const greeting = this.turns === 1 && this.lastGesture === null;
      if ((strength > 0.5 || greeting) && this.cue === null) this.cue = this.gesture();
      this.lastBeat = this.t;
      this.beats += 1;
    }

    // Backchannel: a nod when the caller pauses after speaking a while; a slow one now and then if
    // they keep going. Nods are two kicks, the second smaller (MO-LIS-01 "two small nods").
    if (listening) {
      if (input.youSpeaking) {
        this.youFor += dt;
        if (this.youFor > 4 && this.t > this.nextNod) {
          this.backchannel("on");
          this.nextNod = this.t + 3 + 3 * this.random();
        }
      } else if (this.youWas && this.youFor >= this.o.nodAfter && this.t > this.nextNod) {
        this.backchannel("pause");
        this.nextNod = this.t + 1.5;
      }
      if (!input.youSpeaking) this.youFor = 0;
    } else {
      this.youFor = 0;
      this.pendingNod = null;
    }
    this.youWas = input.youSpeaking;
    if (this.pendingNod !== null && this.t >= this.pendingNod) {
      this.head.kick([1.1, 0, 0]);
      this.pendingNod = null;
    }

    // Held posture for the state, with slow drift.
    const d = (a: number, b: number) => drift(this.t, a, b);
    const glance = thinking && !this.clips ? (this.since < 1.6 ? 1 : 0.45) : 0; // the clip glances instead
    const chest: Vec = speaking ? [1.2 * DEG, 1.0 * DEG * d(0.31, 0.53), 0]
      : listening ? [2.0 * DEG, 0, 0] : thinking ? [-0.5 * DEG, 0, 0] : [0, 0, 0];
    const head: Vec = speaking ? [0.5 * DEG * d(0.47, 0.71), 3.0 * DEG * d(0.23, 0.37), 1.5 * DEG * d(0.29, 0.61)]
      : listening ? [1.5 * DEG, 1.0 * DEG * d(0.17, 0.29), 3.5 * DEG * this.tilt]
      : thinking ? [-3.0 * DEG * glance, 5.0 * DEG * this.side * glance, 1.5 * DEG * this.side * glance]
      : [0, 0, 0];
    // Eased first (about 0.3 s to settle, as a head turn takes): the springs are for kicks, and a
    // step in a spring's target overshoots.
    const k = Math.min(1, dt / 0.12);
    for (let i = 0; i < 3; i++) {
      this.posture.chest[i] += (chest[i] - this.posture.chest[i]) * k;
      this.posture.head[i] += (head[i] - this.posture.head[i]) * k;
    }
    const [c, hd] = [this.posture.chest, this.posture.head];
    this.chest.target.splice(0, 3, ...c);
    this.neck.target.splice(0, 3, hd[0] * 0.4, hd[1] * 0.4, hd[2] * 0.3);
    this.head.target.splice(0, 3, hd[0] * 0.6, hd[1] * 0.6, hd[2] * 0.7);

    // The head lags what carries it: the chest's acceleration pushes it the other way.
    this.chest.step(dt);
    this.neck.step(dt, this.chest.a.map((a) => -0.35 * a) as Vec);
    this.head.step(dt, this.neck.a.map((a) => -0.25 * a) as Vec);

    // Face: brows on strong beats and while thinking, a slight smile after a nod, gaze for thinking.
    this.brow = Math.max(0, this.brow - dt / 0.35);
    this.smile = Math.max(0, this.smile - dt / 1.4);
    const ease = (key: FaceKey, to: number, seconds: number) => {
      this.face[key] += (to - this.face[key]) * Math.min(1, dt / seconds);
    };
    const browUp = Math.max(0.45 * this.brow, thinking ? 0.18 : 0, listening ? 0.08 : 0);
    ease("browInnerUp", browUp, 0.08);
    ease("browOuterUpLeft", 0.6 * browUp, 0.08);
    ease("browOuterUpRight", 0.6 * browUp, 0.08);
    const smile = listening ? 0.12 + 0.18 * Math.min(1, this.smile) : 0;
    ease("mouthSmileLeft", smile, speaking ? 0.06 : 0.25); // off fast when speech starts: visemes win
    ease("mouthSmileRight", smile, speaking ? 0.06 : 0.25); // off fast when speech starts: visemes win
    // Eyes lead the head (fast), up and to the avatar's left (side +1) or right (side -1).
    const up = 0.45 * glance, across = 0.5 * glance;
    ease("eyeLookUpLeft", up, 0.06);
    ease("eyeLookUpRight", up, 0.06);
    ease("eyeLookOutLeft", this.side > 0 ? across : 0, 0.06);
    ease("eyeLookInRight", this.side > 0 ? across : 0, 0.06);
    ease("eyeLookInLeft", this.side < 0 ? across : 0, 0.06);
    ease("eyeLookOutRight", this.side < 0 ? across : 0, 0.06);
  }

  private frame(): ConversationFrame {
    return { gesture: this.cue, listen: this.listenCue, chest: [...this.chest.x], neck: [...this.neck.x], head: [...this.head.x], face: { ...this.face } };
  }

  /**
   * Step on the player's clock and pose the avatar. Call from AvatarPlayer's onFrame (after the
   * clip, before the rig rules, so the correctives see the final pose).
   */
  drive(avatar: AvatarHandle, input: ConversationInput, seconds: number): ConversationFrame {
    const dt = this.last === null ? 0 : Math.max(0, seconds - this.last);
    this.last = seconds;
    this.setListening(avatar.listening.length > 0, avatar.listeningFace);
    const f = this.step(dt, input);
    const turn = (name: string, v: Vec, share = 1) => {
      const bone = avatar.bone(name);
      if (bone) turnInAvatar(bone, avatar.root, v[0] * share, v[1] * share, v[2] * share);
    };
    turn("spine_02", f.chest, 0.5);
    turn("spine_03", f.chest, 0.5);
    turn("neck_01", f.neck);
    turn("head", f.head);
    for (const [key, value] of Object.entries(f.face)) avatar.rig.setKey(key, value);
    if (f.gesture) avatar.playGesture(f.gesture);
    if (f.listen && avatar.playListening(f.listen)) this.listeningStarted(f.listen);
    return f;
  }
}

const parent = new Quaternion();
const root = new Quaternion();
const offset = new Quaternion();
const euler = new Euler();

/**
 * Rotate a bone about its own head by (x, y, z) in the avatar's axes, on top of its current pose.
 * local' = P⁻¹ · R · P · local, where P is the parent's rotation in the avatar's space.
 */
export function turnInAvatar(bone: Bone, avatar: Object3D, x: number, y: number, z: number): void {
  if (!x && !y && !z) return;
  avatar.getWorldQuaternion(root);
  if (bone.parent) bone.parent.getWorldQuaternion(parent);
  else parent.identity();
  parent.premultiply(root.invert()); // parent in the avatar's space
  offset.setFromEuler(euler.set(x, y, z, "YXZ"));
  offset.premultiply(parent.clone().invert()).multiply(parent);
  bone.quaternion.premultiply(offset);
}
