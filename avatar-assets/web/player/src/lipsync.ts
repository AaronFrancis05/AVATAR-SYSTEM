import type { VisemeChunk } from "@avatar/protocol";

/**
 * Live mouth shapes from the agent's viseme chunks, kept in step with the agent's audio as it
 * plays here (FR-RTS-06 3D mode, prompt M5; plan WP5: start the timeline on the audio onset the
 * player detects, fall back to the jaw from the audio level).
 *
 * Feed it the received audio's level every frame (`audio`) and every chunk as it arrives
 * (`receive`); read `weights` every frame. All times are seconds on one clock (performance.now()).
 *
 * - A reply's times count from its first audio sample, so each reply is anchored to the latest
 *   audio onset that followed at least `replyGap` of quiet: a reply always follows the user's turn
 *   and the reply time (over a second), while pauses inside a reply are shorter. An interrupted
 *   reply needs no end time this way.
 * - A chunk can arrive after its audio has started (the agent spreads a sentence's text over the
 *   sentence's audio once it is voiced). Until then the jaw follows the audio level.
 * - When the audio stops (the user interrupts), the mouth closes whatever the timeline says.
 */
export interface LiveVisemeOptions {
  /** RMS level (0 to 1) that counts as speech. */
  speechLevel?: number;
  /** Seconds of quiet before an onset can start a reply. */
  replyGap?: number;
  /** Seconds after the last loud frame before the mouth closes. */
  hold?: number;
  /** Seconds for weights to follow a change (one-pole smoothing). */
  smoothing?: number;
  /** Largest "aa" weight the level fallback opens. */
  fallbackOpen?: number;
}

interface Reply {
  utt: string;
  chunks: VisemeChunk[];
  /** Seconds on the shared clock when its first sample played, once known. */
  anchor: number | null;
  /** Seconds of audio its chunks cover so far. */
  covered: number;
  done: boolean;
  /** Arrival time of each chunk with frames, to measure lead once anchored. */
  arrivals: { start: number; at: number }[];
}

export interface LeadReport {
  utt: string;
  /** Due time minus arrival, ms: negative means late. */
  leads: number[];
}

export class LiveVisemes {
  private readonly o: Required<LiveVisemeOptions>;
  private reply: Reply | null = null;
  private onsets: { t: number; gap: number }[] = [];
  private lastLoud = -Infinity;
  private quietSince = -Infinity;
  private lastAnchor = -Infinity;
  private loud = false;
  private level = 0;
  private peak = 0.05;
  private out: Record<string, number> = {};
  private lastRead: number | null = null;
  readonly reports: LeadReport[] = [];

  constructor(options: LiveVisemeOptions = {}) {
    this.o = { speechLevel: 0.01, replyGap: 0.8, hold: 0.2, smoothing: 0.03, fallbackOpen: 0.55, ...options };
  }

  /** The received audio's RMS level now. */
  audio(level: number, now: number): void {
    this.level = level;
    this.peak = Math.max(level, this.peak * 0.999);
    if (level >= this.o.speechLevel) {
      if (!this.loud) this.onset(now, now - this.quietSince);
      this.loud = true;
      this.lastLoud = now;
    } else if (this.loud) {
      this.loud = false;
      this.quietSince = now;
    }
  }

  /** A chunk from the data channel, already checked with parseVisemeChunk. */
  receive(chunk: VisemeChunk, now: number): void {
    if (!this.reply || this.reply.utt !== chunk.utt) {
      if (this.reply) this.finish();
      this.reply = { utt: chunk.utt, chunks: [], anchor: null, covered: 0, done: false, arrivals: [] };
      const starts = this.onsets.filter((o) => o.gap >= this.o.replyGap && o.t > this.lastAnchor && o.t <= now);
      this.reply.anchor = starts.length ? starts[starts.length - 1].t : null;
      if (this.reply.anchor !== null) this.lastAnchor = this.reply.anchor;
    }
    const r = this.reply;
    r.chunks.push(chunk);
    r.chunks.sort((a, b) => a.seq - b.seq);
    r.covered = Math.max(r.covered, chunk.start + chunk.w.length / chunk.fps);
    if (chunk.w.length) r.arrivals.push({ start: chunk.start, at: now });
    if (chunk.last) r.done = true;
  }

  /** Shape-key weights now, 0 to 1, for every viseme that has moved (others decay to 0). */
  weights(now: number): Record<string, number> {
    const target: Record<string, number> = {};
    const r = this.reply;
    const speaking = now - this.lastLoud <= this.o.hold;
    if (r && r.anchor !== null && r.done && now - r.anchor > r.covered + this.o.hold) this.finish();
    let covered = false;
    if (this.reply?.anchor != null && speaking) {
      const t = now - this.reply.anchor;
      const chunk = this.reply.chunks.find((c) => t >= c.start && t < c.start + c.w.length / c.fps);
      if (chunk) {
        covered = true;
        const f = (t - chunk.start) * chunk.fps;
        const i = Math.floor(f);
        const a = chunk.w[i];
        const b = chunk.w[Math.min(i + 1, chunk.w.length - 1)];
        chunk.names.forEach((name, k) => (target[name] = ((a[k] + (b[k] - a[k]) * (f - i)) / 100)));
      }
    }
    if (!covered && speaking) {
      // No timeline for this moment yet: open the jaw with the loudness.
      const share = Math.min(1, Math.max(0, (this.level / this.peak - 0.15) / 0.6));
      target.aa = share * this.o.fallbackOpen;
    }
    const dt = this.lastRead === null ? 1 : Math.max(0, now - this.lastRead);
    this.lastRead = now;
    const keep = Math.exp(-dt / this.o.smoothing);
    for (const name of new Set([...Object.keys(this.out), ...Object.keys(target)])) {
      const next = (target[name] ?? 0) + ((this.out[name] ?? 0) - (target[name] ?? 0)) * keep;
      this.out[name] = next < 1e-3 ? 0 : next;
    }
    return { ...this.out };
  }

  /** Seconds on the shared clock when the current reply's audio began, if known. */
  get anchor(): number | null {
    return this.reply?.anchor ?? null;
  }

  private onset(now: number, gap: number): void {
    this.onsets = [...this.onsets.filter((o) => now - o.t < 30), { t: now, gap }];
    // A chunk that came before its audio waits for the reply's onset.
    if (this.reply && this.reply.anchor === null && gap >= this.o.replyGap) this.reply.anchor = this.lastAnchor = now;
  }

  private finish(): void {
    const r = this.reply;
    if (r?.anchor != null) {
      this.reports.push({ utt: r.utt, leads: r.arrivals.map((a) => Math.round((r.anchor! + a.start - a.at) * 1000)) });
    }
    this.reply = null;
  }
}

/** RMS of an audio buffer from an AnalyserNode. */
export function rms(samples: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < samples.length; i += 1) sum += samples[i] * samples[i];
  return Math.sqrt(sum / Math.max(1, samples.length));
}
