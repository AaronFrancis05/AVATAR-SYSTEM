import { parseVisemeChunk, VISEMES_TOPIC } from "@avatar/protocol";
import { Room, RoomEvent, Track, type RemoteTrack } from "livekit-client";
import { LiveVisemes, rms } from "./lipsync";

/** What the agent is doing (LiveKit's `lk.agent.state` attribute). */
export type AgentState = "initializing" | "idle" | "listening" | "thinking" | "speaking";

/** A finished line of the conversation, in the language it was spoken (FR-RTS-08 captions). */
export interface Caption { from: "agent" | "you"; text: string }

/** Where a conversation's room comes from: a token for one room that also dispatches the agent. */
export interface Join { url: string; token: string; room: string }

/** The demo page's dev server (vite.config.ts): GET /token, this machine only. */
export async function devJoin(): Promise<Join> {
  const response = await fetch("/token");
  if (!response.ok) throw new Error(await response.text());
  return (await response.json()) as Join;
}

/**
 * A live conversation with the agent worker: joins a new room (from `join`: the demo's /token, or
 * the web app's session for a persona), sends the microphone, plays the agent's audio and turns
 * its viseme chunks into mouth shapes on the audio's own clock.
 *
 * The level is read from the received track before the speakers, so the mouth leads the sound by
 * the browser's output latency (AudioContext.outputLatency, tens of ms). That direction is the
 * tolerant one in ITU-R BT.1359 (sound late by up to 125 ms is not detected).
 */
export class Talk {
  readonly visemes = new LiveVisemes();
  private room: Room | null = null;
  private context: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private buffer = new Float32Array(1024);
  private element: HTMLMediaElement | null = null;
  /** Chunks that failed parseVisemeChunk. */
  rejected = 0;
  /** The agent's state, as last reported; null before it says. */
  agentState: AgentState | null = null;
  /** RMS level of the agent's audio at the last weights() call. */
  level = 0;

  /** Called once the agent's audio track arrives. */
  onAgentAudio: (() => void) | null = null;
  /** Called when the agent starts listening, thinking or speaking. */
  onAgentState: ((state: AgentState) => void) | null = null;
  /** Called with each finished line, the caller's and the agent's. */
  onCaption: ((caption: Caption) => void) | null = null;
  /** Called when the room closes under the call (the agent ended it, or the link dropped). */
  onDisconnected: (() => void) | null = null;

  async start(status: (text: string) => void, join: () => Promise<Join> = devJoin): Promise<void> {
    status("getting a token");
    const { url, token, room: name } = await join();
    // The page's click allows audio to start; create the context inside that gesture.
    this.context = new AudioContext();
    const room = new Room();
    this.room = room;
    room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
      if (track.kind !== Track.Kind.Audio || !this.context) return;
      this.element = track.attach();
      document.body.appendChild(this.element);
      const source = this.context.createMediaStreamSource(new MediaStream([track.mediaStreamTrack]));
      this.analyser = this.context.createAnalyser();
      this.analyser.fftSize = 1024;
      source.connect(this.analyser);
      status(`talking in ${name}: agent audio received`);
      this.onAgentAudio?.();
    });
    room.on(RoomEvent.DataReceived, (payload: Uint8Array, _participant, _kind, topic?: string) => {
      if (topic !== VISEMES_TOPIC) return;
      try {
        this.visemes.receive(parseVisemeChunk(JSON.parse(new TextDecoder().decode(payload))), performance.now() / 1000);
      } catch (error) {
        this.rejected += 1;
        console.warn(error);
      }
    });
    room.on(RoomEvent.ParticipantAttributesChanged, (changed, participant) => {
      const state = changed["lk.agent.state"];
      if (state && participant !== room.localParticipant) {
        this.agentState = state as AgentState;
        this.onAgentState?.(this.agentState);
      }
    });
    // The agent sends both sides' transcripts, one text stream per line; the caller's lines carry
    // the caller's identity.
    // The caller's interim transcripts come as streams of their own marked lk.transcription_final
    // "false"; only the final one is a caption (the widget showed "Hello." three times, 2026-11-28).
    // The agent's lines are one stream each, opened before the text exists and so also marked
    // "false" (livekit-agents room_io/_output.py); they are complete when the stream closes. A
    // stream cut by the call ending rejects; that line is simply dropped.
    room.registerTextStreamHandler("lk.transcription", async (reader, sender) => {
      const you = sender.identity === room.localParticipant.identity;
      if (you && reader.info.attributes?.["lk.transcription_final"] === "false") return;
      let text: string;
      try {
        text = (await reader.readAll()).trim();
      } catch {
        return;
      }
      if (text) this.onCaption?.({ from: you ? "you" : "agent", text });
    });
    room.on(RoomEvent.Disconnected, () => {
      status("disconnected");
      if (this.room === room) this.onDisconnected?.();
    });
    // From this laptop the first signal attempt through the project URL sometimes hangs (30 s with
    // no answer, headless Chrome, 2026-11-17), then the SDK's retry on another region's address
    // joins in 1.4 s. A short signal limit reaches that retry sooner; try the whole join twice.
    // No prepareConnection: it has no time limit and once held the join for over 30 s.
    status("connecting");
    const options = { websocketTimeout: 8_000, peerConnectionTimeout: 20_000 };
    try {
      await room.connect(url, token, options);
    } catch (first) {
      status(`connecting again after: ${String(first)}`);
      await room.connect(url, token, options);
    }
    await room.localParticipant.setMicrophoneEnabled(true);
    status(`talking in ${name}: waiting for the agent`);
  }

  /** Mouth shapes now (call once per frame); empty before the agent's audio arrives. */
  weights(): Record<string, number> {
    const now = performance.now() / 1000;
    if (this.analyser) {
      this.analyser.getFloatTimeDomainData(this.buffer);
      this.level = rms(this.buffer);
      this.visemes.audio(this.level, now);
    }
    return this.visemes.weights(now);
  }

  /** Whether the caller is speaking now (LiveKit's voice activity on the local microphone). */
  get youSpeaking(): boolean {
    return this.room?.localParticipant.isSpeaking ?? false;
  }

  /** Output latency of this browser's audio, in ms, when it reports one. */
  get outputLatencyMs(): number | null {
    return this.context?.outputLatency ? Math.round(this.context.outputLatency * 1000) : null;
  }

  /** Turns the microphone on or off mid-call; the call stays up either way. */
  async setMicrophone(on: boolean): Promise<void> {
    await this.room?.localParticipant.setMicrophoneEnabled(on);
  }

  async stop(): Promise<void> {
    const room = this.room;
    this.room = null; // a stop we asked for is not a dropped call
    await room?.disconnect();
    this.element?.remove();
    await this.context?.close();
    this.context = this.analyser = this.element = null;
    this.agentState = null;
    this.level = 0;
  }
}
