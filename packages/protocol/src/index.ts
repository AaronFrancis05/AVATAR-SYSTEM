/**
 * Messages between the agent and the browser (docs/architecture.md: "data channel for visemes,
 * state, captions"). The Python side is services/agent/src/avatar_agent/visemes.py; both are held
 * to fixtures/visemes.json by their tests.
 */

/** LiveKit data topic that carries VisemeChunk messages (reliable delivery). */
export const VISEMES_TOPIC = "visemes";

/** The 15 viseme shape keys (specs/visemes.yaml); `sil` moves nothing and is never sent. */
export const VISEMES = ["sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "ih", "oh", "ou"] as const;
export type Viseme = (typeof VISEMES)[number];

/**
 * Mouth shapes for one stretch of an agent reply (FR-RTS-06 3D mode, prompt M5).
 *
 * Times count from the reply's first audio sample, so the player only needs to know when that
 * sample played. A reply comes as several chunks, one or more per sentence, in `seq` order; a
 * chunk can arrive after its audio has started playing (the agent can only spread a sentence's
 * text over its audio once the whole sentence is voiced).
 */
export interface VisemeChunk {
  v: 1;
  type: "visemes";
  /** One agent reply; a new id starts a new timeline. */
  utt: string;
  /** Order within the reply, from 0. */
  seq: number;
  /** Seconds from the reply's first audio sample to this chunk's first frame. */
  start: number;
  /** Frames per second of `w`. */
  fps: number;
  /** The visemes this chunk moves, in the column order of `w`. */
  names: Viseme[];
  /** One row per frame: each name's weight, 0 to 100. */
  w: number[][];
  /** How the timing was made: "text" (text spread over the audio) or "phonemes" (voice timings). */
  src: "text" | "phonemes";
  /** True on the reply's final chunk. */
  last: boolean;
}

/** Checks a decoded message; returns it typed, or throws naming the first problem. */
export function parseVisemeChunk(data: unknown): VisemeChunk {
  const m = data as Partial<VisemeChunk> | null;
  const fail = (why: string): never => {
    throw new Error(`bad viseme chunk: ${why}`);
  };
  if (!m || typeof m !== "object") fail("not an object");
  if (m!.v !== 1) fail(`version ${String(m!.v)}`);
  if (m!.type !== "visemes") fail(`type ${String(m!.type)}`);
  if (typeof m!.utt !== "string" || !m!.utt) fail("utt");
  if (!Number.isInteger(m!.seq) || m!.seq! < 0) fail("seq");
  if (typeof m!.start !== "number" || !(m!.start! >= 0)) fail("start");
  if (typeof m!.fps !== "number" || !(m!.fps! > 0)) fail("fps");
  if (!Array.isArray(m!.names) || m!.names!.some((n) => !VISEMES.includes(n) || n === "sil")) fail("names");
  if (new Set(m!.names).size !== m!.names!.length) fail("names repeat");
  if (!Array.isArray(m!.w)) fail("w");
  for (const row of m!.w!) {
    if (!Array.isArray(row) || row.length !== m!.names!.length) fail("a row's length is not the number of names");
    if (row.some((x) => !Number.isInteger(x) || x < 0 || x > 100)) fail("a weight outside 0 to 100");
  }
  if (m!.src !== "text" && m!.src !== "phonemes") fail("src");
  if (typeof m!.last !== "boolean") fail("last");
  return m as VisemeChunk;
}

/** Seconds of audio a chunk covers. */
export function chunkSeconds(chunk: VisemeChunk): number {
  return chunk.w.length / chunk.fps;
}
