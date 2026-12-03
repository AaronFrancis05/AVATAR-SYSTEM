/**
 * Web SDK (FR-DEV-01, UC-06): join a live avatar session from a browser.
 *
 *   <script type="module">
 *     import { AvatarSession } from "https://avatars.remwa.tech/sdk/v1.js";
 *     const session = new AvatarSession({ sessionUrl: "/api/avatar-session" });
 *     session.on("caption", (c) => console.log(c.from, c.text));
 *     await session.start();          // call from a click: browsers start audio only on a gesture
 *   </script>
 *
 * The API key never reaches the browser. The customer's own server calls POST /api/v1/sessions
 * with it and hands the browser the response (or just room_url and client_token); `sessionUrl` is
 * that server route, called with POST. A client token is good for one room for 10 minutes.
 *
 * The agent opens every call by saying it is an AI (FR-RTS-11); pages that show the session must
 * also keep a visible AI label up (the widget does).
 */
import { type AgentState, type Caption, type Join, Talk } from "@avatar/player/talk";

export type { AgentState, Caption };

/** What POST /api/v1/sessions returns, or the two fields the browser needs from it. */
export interface SessionGrant {
  room_url: string;
  client_token: string;
  /** The session's ID, when the server passes it on. */
  id?: string;
  room?: string;
}

export interface AvatarSessionOptions {
  /** The customer's server route that returns a SessionGrant (called with POST). */
  sessionUrl?: string;
  /** Or a function that returns one, for apps that fetch it their own way. */
  getSession?: () => Promise<SessionGrant>;
  /** Extra fetch options for sessionUrl (headers, credentials, a JSON body). */
  fetchInit?: RequestInit;
  /**
   * Where the platform's API is, for asking for a slow avatar again: by default the site this
   * SDK was loaded from, else https://avatars.remwa.tech.
   */
  apiBase?: string;
}

export type Phase = "idle" | "connecting" | "waiting" | "retrying" | "live" | "ended";

/**
 * The hosted avatar sleeps when idle and takes 10 to 20 s to wake. If it has not joined this long
 * after the call connects, the SDK asks for it once more (a sleeping agent ignored the first
 * request on 2026-12-03 and woke on a later one).
 */
export const AGENT_RETRY_MS = 25_000;
const DEFAULT_API = "https://avatars.remwa.tech";

function defaultApiBase(): string {
  try {
    const here = new URL(import.meta.url);
    if (here.protocol === "https:" || here.protocol === "http:") return here.origin;
  } catch { /* not loaded as a module from a URL */ }
  return DEFAULT_API;
}

/**
 * Asks the platform for the avatar again in this call's room, proving the room with the client
 * token. True when the platform took the request. Never throws: the caller's own timer decides
 * when to give up.
 */
export async function requestAgentAgain(apiBase: string, clientToken: string, fetcher: typeof fetch = fetch): Promise<boolean> {
  try {
    const r = await fetcher(new URL("/api/v1/sessions/retry-agent", apiBase).href, {
      method: "POST", headers: { authorization: `Bearer ${clientToken}` }, credentials: "omit",
    });
    return r.ok;
  } catch {
    return false;
  }
}

export interface AvatarSessionEvents {
  /** The call moved on: connecting, waiting for the avatar, retrying (asked for it again), live, ended. */
  phase: Phase;
  /** The avatar is listening, thinking or speaking. */
  state: AgentState;
  /** A finished line of the conversation, the caller's or the avatar's (captions, FR-RTS-08). */
  caption: Caption;
  /** The call ended; `reason` is "user" when this page ended it. */
  ended: { reason: "user" | "disconnected" | "error"; error?: string };
}

type Handler<T> = (value: T) => void;

/** Reads a SessionGrant from the customer's route, with a clear error for each wrong answer. */
export async function fetchSessionGrant(url: string, init: RequestInit = {}, fetcher: typeof fetch = fetch): Promise<SessionGrant> {
  const response = await fetcher(url, { method: "POST", ...init });
  const text = await response.text();
  if (!response.ok) {
    let message = text.slice(0, 200);
    try {
      const body = JSON.parse(text) as { error?: { message?: string }; message?: string };
      message = body.error?.message ?? body.message ?? message;
    } catch { /* not JSON: keep the text */ }
    throw new Error(response.status === 402
      ? `The avatar's monthly minutes are used up. ${message}`.trim()
      : `The session could not start (${response.status}). ${message}`.trim());
  }
  let body: Partial<SessionGrant>;
  try {
    body = JSON.parse(text) as Partial<SessionGrant>;
  } catch {
    throw new Error("The session route did not answer with JSON");
  }
  if (typeof body.room_url !== "string" || typeof body.client_token !== "string") {
    throw new Error("The session route's answer has no room_url and client_token (pass on POST /api/v1/sessions' response)");
  }
  return body as SessionGrant;
}

/**
 * One live conversation. Create it, subscribe with `on`, then `start()` from a click. Mouth
 * shapes for a 3D avatar come from `weights()` each frame (the widget drives @avatar/player with it).
 */
export class AvatarSession {
  phase: Phase = "idle";
  state: AgentState | null = null;
  microphone = true;
  /** The session's ID once started, when the server passed it on. */
  id: string | null = null;
  private talk: Talk | null = null;
  private retry: ReturnType<typeof setTimeout> | null = null;
  private handlers = new Map<keyof AvatarSessionEvents, Set<Handler<never>>>();
  private readonly options: AvatarSessionOptions;

  constructor(options: AvatarSessionOptions) {
    if (!options.sessionUrl && !options.getSession) throw new Error("AvatarSession needs sessionUrl or getSession");
    this.options = options;
  }

  on<K extends keyof AvatarSessionEvents>(event: K, handler: Handler<AvatarSessionEvents[K]>): () => void {
    let set = this.handlers.get(event);
    if (!set) this.handlers.set(event, (set = new Set()));
    set.add(handler as Handler<never>);
    return () => set.delete(handler as Handler<never>);
  }

  private emit<K extends keyof AvatarSessionEvents>(event: K, value: AvatarSessionEvents[K]): void {
    for (const handler of (this.handlers.get(event) ?? []) as Set<Handler<AvatarSessionEvents[K]>>) {
      try {
        handler(value);
      } catch (error) {
        console.error(error);
      }
    }
  }

  private setPhase(phase: Phase): void {
    if (this.phase === phase) return;
    this.phase = phase;
    this.emit("phase", phase);
  }

  /** Joins the room and turns the microphone on. Call it from a user gesture. */
  async start(): Promise<void> {
    if (this.phase !== "idle" && this.phase !== "ended") throw new Error(`already ${this.phase}`);
    const talk = new Talk();
    this.talk = talk;
    this.state = null;
    this.microphone = true;
    this.setPhase("connecting");
    talk.onAgentState = (state) => {
      if (this.talk !== talk) return;
      this.state = state;
      this.emit("state", state);
    };
    talk.onCaption = (caption) => { if (this.talk === talk) this.emit("caption", caption); };
    talk.onAgentAudio = () => { if (this.talk === talk) this.setPhase("live"); };
    talk.onDisconnected = () => { if (this.talk === talk) void this.finish("disconnected"); };
    let token = "";
    const join = async (): Promise<Join> => {
      const grant = this.options.getSession
        ? await this.options.getSession()
        : await fetchSessionGrant(this.options.sessionUrl!, this.options.fetchInit);
      this.id = grant.id ?? null;
      token = grant.client_token;
      return { url: grant.room_url, token: grant.client_token, room: grant.room ?? "" };
    };
    try {
      await talk.start(() => undefined, join);
      // The agent's audio may already have arrived (phase live) while the microphone was starting.
      if (this.talk === talk && (this.phase as Phase) === "connecting") {
        this.setPhase("waiting");
        this.retry = setTimeout(() => {
          if (this.talk !== talk || this.phase !== "waiting") return;
          this.setPhase("retrying");
          void requestAgentAgain(this.options.apiBase ?? defaultApiBase(), token);
        }, AGENT_RETRY_MS);
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      await this.finish("error", /permission|notallowed|denied/i.test(message)
        ? "Allow the microphone to talk, then try again." : message);
      throw error;
    }
  }

  /** Mutes or unmutes the caller's microphone without ending the call. */
  async setMicrophone(on: boolean): Promise<void> {
    await this.talk?.setMicrophone(on);
    this.microphone = on;
  }

  /** Mouth shapes now, by viseme name (sil, PP, FF, ... ou), 0 to 1; call once per frame. */
  weights(): Record<string, number> {
    return this.talk?.weights() ?? {};
  }

  /**
   * What the avatar's body motion reads each frame (@avatar/player/conversation): the agent's
   * state, its audio level and whether the caller is speaking. Call after weights().
   */
  motion(): { state: AgentState | null; level: number; youSpeaking: boolean } {
    return { state: this.state, level: this.talk?.level ?? 0, youSpeaking: this.talk?.youSpeaking ?? false };
  }

  /** Ends the call. Safe to call twice. */
  async end(): Promise<void> {
    await this.finish("user");
  }

  private async finish(reason: AvatarSessionEvents["ended"]["reason"], error?: string): Promise<void> {
    const talk = this.talk;
    if (!talk) return;
    this.talk = null;
    if (this.retry) clearTimeout(this.retry);
    this.retry = null;
    this.state = null;
    await talk.stop().catch(() => undefined);
    this.setPhase("ended");
    this.emit("ended", error ? { reason, error } : { reason });
  }
}
