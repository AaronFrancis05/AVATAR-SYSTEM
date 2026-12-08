/**
 * The M2 listening clips (make_listening.py). Their neck and head turns are in
 * listening.motion.glb and play as additive clips over the idle loop; their face curves are in
 * listening.face.json, because the web export keeps bones only. ConversationMotion picks the
 * moments and plays the face curves in step with the bones.
 */

export const LISTENING = {
  nod: "MO-LIS-01",
  slowNod: "MO-LIS-02",
  tilt: "MO-LIS-03",
  mmHm: "MO-LIS-04",
  thinkingGlance: "MO-LIS-05",
  warmSmile: "MO-LIS-06",
} as const;

/** listening.face.json: frames per second, and per clip one list of weights per face key. */
export interface ListeningFace {
  fps: number;
  clips: Record<string, Record<string, number[]>>;
}

/**
 * Face weights of a clip `seconds` after it started (linear between frames), or null once it has
 * ended or when the clip moves no face key (MO-LIS-01 and 02 are head only).
 */
export function sampleFace(face: ListeningFace, clip: string, seconds: number): Record<string, number> | null {
  const curves = face.clips[clip];
  if (!curves || !Object.keys(curves).length || seconds < 0) return null;
  const at = seconds * face.fps;
  const out: Record<string, number> = {};
  let ended = true;
  for (const [key, values] of Object.entries(curves)) {
    if (at > values.length - 1) {
      out[key] = 0;
      continue;
    }
    ended = false;
    const i = Math.floor(at);
    const s = at - i;
    out[key] = values[i] + (values[Math.min(i + 1, values.length - 1)] - values[i]) * s;
  }
  return ended ? null : out;
}

/** Face keys a listening clip uses on the mouth; they drop to zero while the avatar speaks. */
export function isMouthKey(key: string): boolean {
  return key.startsWith("mouth") || key.startsWith("cheek") || key.startsWith("jaw");
}
