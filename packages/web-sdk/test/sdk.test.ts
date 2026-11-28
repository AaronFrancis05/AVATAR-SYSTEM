import { beforeEach, describe, expect, it, vi } from "vitest";

// A stand-in for the LiveKit-backed Talk: records calls and lets a test fire its callbacks.
const talks: FakeTalk[] = [];
class FakeTalk {
  onAgentAudio: (() => void) | null = null;
  onAgentState: ((s: string) => void) | null = null;
  onCaption: ((c: { from: string; text: string }) => void) | null = null;
  onDisconnected: (() => void) | null = null;
  joined: { url: string; token: string; room: string } | null = null;
  mic: boolean[] = [];
  stopped = 0;
  fail: Error | null = null;
  constructor() { talks.push(this); }
  async start(_status: unknown, join: () => Promise<{ url: string; token: string; room: string }>) {
    this.joined = await join();
    if (this.fail) throw this.fail;
  }
  async setMicrophone(on: boolean) { this.mic.push(on); }
  weights() { return { aa: 0.5 }; }
  async stop() { this.stopped += 1; }
}
vi.mock("@avatar/player/talk", () => ({ Talk: FakeTalk }));

const { AvatarSession, fetchSessionGrant } = await import("../src/index");

const grant = { id: "s-1", room_url: "wss://lk.example", client_token: "tok", room: "r-1", persona_id: "p" };
const reply = (status: number, body: unknown) =>
  vi.fn(async () => new Response(typeof body === "string" ? body : JSON.stringify(body), { status }));

beforeEach(() => { talks.length = 0; });

describe("fetchSessionGrant (FR-DEV-01)", () => {
  it("posts to the customer's route and accepts POST /sessions' response as it is", async () => {
    const f = reply(201, grant);
    await expect(fetchSessionGrant("/api/avatar", { headers: { x: "1" } }, f)).resolves.toMatchObject(grant);
    expect(f).toHaveBeenCalledWith("/api/avatar", { method: "POST", headers: { x: "1" } });
  });

  it("says plainly when the monthly minutes are used up (FR-BIL-02, HTTP 402)", async () => {
    const f = reply(402, { error: { code: "allowance_used", message: "This organisation has used its 60 free live minutes" } });
    await expect(fetchSessionGrant("/x", {}, f)).rejects.toThrow(/monthly minutes are used up\. This organisation has used/);
  });

  it("refuses answers without a room and token, and non-JSON", async () => {
    await expect(fetchSessionGrant("/x", {}, reply(200, { token: "t" }))).rejects.toThrow(/no room_url and client_token/);
    await expect(fetchSessionGrant("/x", {}, reply(200, "<html>"))).rejects.toThrow(/did not answer with JSON/);
    await expect(fetchSessionGrant("/x", {}, reply(500, "boom"))).rejects.toThrow(/could not start \(500\)\. boom/);
  });
});

describe("AvatarSession", () => {
  it("needs a way to get a session", () => {
    expect(() => new AvatarSession({})).toThrow(/sessionUrl or getSession/);
  });

  it("moves through connecting, waiting and live, and passes on states and captions", async () => {
    const s = new AvatarSession({ getSession: async () => grant });
    const phases: string[] = [], states: string[] = [], captions: string[] = [];
    s.on("phase", (p) => phases.push(p));
    s.on("state", (x) => states.push(x));
    s.on("caption", (c) => captions.push(`${c.from}:${c.text}`));
    await s.start();
    const t = talks[0];
    expect(t.joined).toEqual({ url: grant.room_url, token: "tok", room: "r-1" });
    expect(s.id).toBe("s-1");
    t.onAgentAudio!();
    t.onAgentState!("speaking");
    t.onCaption!({ from: "agent", text: "Hello" });
    expect(phases).toEqual(["connecting", "waiting", "live"]);
    expect(states).toEqual(["speaking"]);
    expect(captions).toEqual(["agent:Hello"]);
    expect(s.weights()).toEqual({ aa: 0.5 });
  });

  it("mutes without ending, ends once, and reports who ended it", async () => {
    const s = new AvatarSession({ getSession: async () => grant });
    const ended: unknown[] = [];
    s.on("ended", (e) => ended.push(e));
    await s.start();
    await s.setMicrophone(false);
    expect(talks[0].mic).toEqual([false]);
    expect(s.microphone).toBe(false);
    await s.end();
    await s.end();
    expect(talks[0].stopped).toBe(1);
    expect(ended).toEqual([{ reason: "user" }]);
    expect(s.phase).toBe("ended");
    expect(s.weights()).toEqual({});
  });

  it("reports a dropped call, and a refused microphone in plain words", async () => {
    const s = new AvatarSession({ getSession: async () => grant });
    const ended: unknown[] = [];
    s.on("ended", (e) => ended.push(e));
    await s.start();
    talks[0].onDisconnected!();
    await vi.waitFor(() => expect(ended).toEqual([{ reason: "disconnected" }]));

    const again = new AvatarSession({ getSession: async () => grant });
    again.on("ended", (e) => ended.push(e));
    const start = again.start();
    talks[1].fail = new Error("NotAllowedError: Permission denied");
    await expect(start).rejects.toThrow(/Permission denied/);
    expect(ended[1]).toEqual({ reason: "error", error: "Allow the microphone to talk, then try again." });
  });

  it("ignores events from a call that has already ended", async () => {
    const s = new AvatarSession({ getSession: async () => grant });
    const captions: unknown[] = [];
    s.on("caption", (c) => captions.push(c));
    await s.start();
    const old = talks[0];
    await s.end();
    old.onCaption!({ from: "agent", text: "late" });
    expect(captions).toEqual([]);
  });
});
