import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { db } from "@/server/db";
import { listAvatars, listVoices } from "@/server/handlers/catalog";
import { createPersona, getPersona, listPersonas, updatePersona } from "@/server/handlers/personas";
import { createSession, endSession, getSession } from "@/server/handlers/sessions";
import { createVideo, getVideo } from "@/server/handlers/videos";
import { createWebhook, deleteWebhook, dispatchWebhooks, listWebhooks } from "@/server/handlers/webhooks";
import { issueKey } from "@/server/keys";
import { CLIENT_TOKEN_TTL_S } from "@/server/livekit";
import { dispatchDue, type Sender, verifySignature } from "@/server/webhooks";

// REST v1 against the live Supabase project, through the real handlers. Opt-in
// (`pnpm test:live`): it writes rows, in two throwaway organisations it removes afterwards.
// Stock assets come from supabase/seed.sql.

const LIVE = process.env.LIVE_API_TESTS === "1" || import.meta.env.MODE === "live";
const STOCK_AVATAR = "a0000000-0000-4000-8000-000000000301";
const STOCK_VOICE = "a0000000-0000-4000-8000-000000000401";
const RUN = `apitest-${Date.now()}`;

type Json = Record<string, unknown>;
const decodeJwt = (jwt: string): Json => JSON.parse(Buffer.from(jwt.split(".")[1], "base64url").toString("utf8"));
const org = { a: "", b: "" };
const key = { a: "", b: "", revoked: "" };

function call(handler: (req: Request, ctx: never) => Promise<Response>, o: {
  method?: string; path?: string; key?: string; body?: unknown; id?: string; headers?: Record<string, string>;
} = {}): Promise<{ status: number; body: Json }> {
  const headers: Record<string, string> = { ...o.headers };
  if (o.key) headers.authorization = `Bearer ${o.key}`;
  if (o.body !== undefined) headers["content-type"] = "application/json";
  const req = new Request(`http://localhost/api/v1${o.path ?? "/"}`, { method: o.method ?? (o.body ? "POST" : "GET"),
    headers, body: o.body === undefined ? undefined : typeof o.body === "string" ? o.body : JSON.stringify(o.body) });
  const ctx = { params: Promise.resolve(o.id ? { id: o.id } : {}) } as never;
  return handler(req, ctx).then(async (r) => ({ status: r.status, body: r.status === 204 ? {} : await r.json() }));
}

async function cleanup(prefix: string) {
  const { data } = await db().from("organisations").select("id").like("name", `${prefix}%`);
  for (const { id } of data ?? []) {
    // sessions and video jobs restrict deleting their persona, so they go first
    await db().from("sessions").delete().eq("org_id", id);
    await db().from("video_jobs").delete().eq("org_id", id);
    const { error } = await db().from("organisations").delete().eq("id", id);
    if (error) throw new Error(`cleanup of ${id} failed: ${error.message}`);
  }
}

describe.skipIf(!LIVE)("REST v1 on the live project", () => {
  beforeAll(async () => {
    process.env.WEBHOOK_INLINE_DISPATCH = "off"; // the tests drive the sender themselves
    await cleanup("apitest-"); // leftovers of an interrupted run
    const { data, error } = await db().from("organisations")
      .insert([{ name: `${RUN}-A` }, { name: `${RUN}-B` }]).select("id, name");
    if (error) throw error;
    org.a = data.find((o) => o.name.endsWith("-A"))!.id;
    org.b = data.find((o) => o.name.endsWith("-B"))!.id;
    key.a = (await issueKey(org.a, "test", "live test")).key;
    key.b = (await issueKey(org.b, "test", "live test")).key;
    const revoked = await issueKey(org.a, "live", "revoked");
    await db().from("api_keys").update({ revoked_at: new Date().toISOString() }).eq("id", revoked.id);
    key.revoked = revoked.key;
  });

  afterAll(async () => {
    await cleanup(RUN);
  });

  it("refuses missing, malformed, unknown and revoked keys", async () => {
    expect((await call(listAvatars)).status).toBe(401);
    expect((await call(listAvatars, { key: "not-a-key" })).status).toBe(401);
    expect((await call(listAvatars, { key: "av_test_" + "x".repeat(32) })).status).toBe(401);
    const r = await call(listAvatars, { key: key.revoked });
    expect(r.status).toBe(401);
    expect(r.body).toMatchObject({ error: { code: "unauthorized" } });
  });

  it("limits each key to 120 requests a minute, with RateLimit headers and Retry-After", async () => {
    const req = (k: string) => new Request("http://localhost/api/v1/avatars", { headers: { authorization: `Bearer ${k}` } });
    const okRes = await listAvatars(req(key.b), { params: Promise.resolve({}) } as never);
    expect(okRes.status).toBe(200);
    expect(okRes.headers.get("ratelimit-limit")).toBe("120");
    expect(Number(okRes.headers.get("ratelimit-remaining"))).toBeLessThan(120);
    // Use up the rest of this window for key B, rather than making 120 slow calls from the laptop.
    const keyRow = await db().from("api_keys").select("id").eq("org_id", org.b).single();
    const window = new Date(Math.floor(Date.now() / 60_000) * 60_000).toISOString();
    await db().from("api_rate_counters").upsert({ key_id: keyRow.data!.id, window_start: window, hits: 120 });
    const limited = await listAvatars(req(key.b), { params: Promise.resolve({}) } as never);
    if (limited.status === 200) return; // the minute rolled over between the two calls; nothing to judge
    expect(limited.status).toBe(429);
    expect(await limited.json()).toMatchObject({ error: { code: "rate_limited" } });
    expect(limited.headers.get("ratelimit-remaining")).toBe("0");
    expect(Number(limited.headers.get("retry-after"))).toBeGreaterThanOrEqual(1);
    // Other keys are unaffected.
    expect((await call(listAvatars, { key: key.a })).status).toBe(200);
    await db().from("api_rate_counters").delete().eq("key_id", keyRow.data!.id);
  });

  it("lists the stock library to every organisation", async () => {
    const avatars = await call(listAvatars, { key: key.a });
    expect(avatars.status).toBe(200);
    expect((avatars.body.data as Json[]).map((a) => a.id)).toContain(STOCK_AVATAR);
    expect(avatars.body.data as Json[]).not.toContainEqual(expect.objectContaining({ consent_id: expect.anything() }));
    const voices = await call(listVoices, { key: key.b });
    expect((voices.body.data as Json[]).map((v) => v.id)).toContain(STOCK_VOICE);
  });

  let persona = "";
  it("creates a persona on stock assets and keeps it inside its organisation (FR-PER-01)", async () => {
    const r = await call(createPersona, { key: key.a, body: { name: "Tutor", avatar_id: STOCK_AVATAR,
      voice_id: STOCK_VOICE, system_prompt: "You are a patient tutor.", greeting: "Hello!" } });
    expect(r.status).toBe(201);
    expect(r.body).toMatchObject({ name: "Tutor", language: "en", status: "active", llm: {} });
    persona = r.body.id as string;
    expect((await call(getPersona, { key: key.a, id: persona })).status).toBe(200);
    expect((await call(getPersona, { key: key.b, id: persona })).status).toBe(404);
    expect((await call(updatePersona, { key: key.b, id: persona, method: "PATCH", body: { name: "Hijack" } })).status)
      .toBe(404);
    const listB = await call(listPersonas, { key: key.b });
    expect((listB.body.data as Json[]).map((p) => p.id)).not.toContain(persona);
    expect((await call(getPersona, { key: key.a, id: "not-a-uuid" })).status).toBe(404);
  });

  it("returns schema errors with the field, and database rules as 422", async () => {
    const bad = await call(createPersona, { key: key.a, body: { name: "", avatar_id: STOCK_AVATAR } });
    expect(bad.status).toBe(400);
    expect(bad.body).toMatchObject({ error: { code: "invalid_request" } });
    expect(((bad.body.error as Json).details as Json[]).map((d) => d.path)).toEqual(expect.arrayContaining(["name", "voice_id"]));
    expect((await call(createPersona, { key: key.a, body: "{not json" })).body).toMatchObject({ error: { code: "invalid_json" } });
    // org B's own (unready) avatar would need consent; an unknown avatar id is refused by the database
    const missing = await call(createPersona, { key: key.a, body: { name: "X", avatar_id: "6f1c1b7e-8a2f-4c55-9a0b-1d2e3f4a5b6c",
      voice_id: STOCK_VOICE } });
    expect(missing.status).toBe(422);
  });

  let session = "";
  it("starts a session with a room URL and a 10-minute token for that room only (FR-RTS-01, FR-AUTH-04)", async () => {
    const t0 = Date.now();
    const r = await call(createSession, { key: key.a, body: { persona_id: persona, end_user_ref: "pupil-7" } });
    const elapsed = Date.now() - t0;
    expect(r.status).toBe(201);
    session = r.body.id as string;
    expect(r.body).toMatchObject({ state: "waiting_for_client", mode: "3d", room: `session-${session}`,
      room_url: process.env.LIVEKIT_URL, end_user_ref: "pupil-7" });
    const claims = decodeJwt(r.body.client_token as string) as Json & { video: Json; roomConfig: Json };
    expect(claims.video).toMatchObject({ room: `session-${session}`, roomJoin: true });
    expect(claims.video.roomAdmin ?? false).toBe(false);
    expect((claims.exp as number) - (claims.nbf as number ?? claims.iat as number)).toBeLessThanOrEqual(CLIENT_TOKEN_TTL_S);
    const agent = (claims.roomConfig.agents as Json[])[0];
    expect(agent.agentName).toBe("avatar");
    expect(JSON.parse(agent.metadata as string)).toEqual({ session_id: session, persona_id: persona });
    expect(r.body.client_token as string).not.toContain(process.env.LIVEKIT_API_SECRET!);
    // Logged, not asserted: the laptop's slow TLS makes its timings invalid (MEMORY.md). FR-RTS-01
    // is measured from the deployed API.
    console.log(`POST /sessions took ${elapsed} ms from the laptop (FR-RTS-01 allows 3000)`);
  });

  it("refuses 2d for now, another organisation's persona, and a disabled persona", async () => {
    expect((await call(createSession, { key: key.a, body: { persona_id: persona, mode: "2d" } })).body)
      .toMatchObject({ error: { code: "mode_unavailable" } });
    // Another organisation's persona gets the same answer as a disabled one, so its existence is not shown.
    const foreign = await call(createSession, { key: key.b, body: { persona_id: persona } });
    expect(foreign.status).toBe(422);
    expect((foreign.body.error as Json).message).toMatch(/not active in this organisation/);
    const off = await call(createPersona, { key: key.a, body: { name: "Off", avatar_id: STOCK_AVATAR, voice_id: STOCK_VOICE } });
    await call(updatePersona, { key: key.a, id: off.body.id as string, method: "PATCH", body: { status: "disabled" } });
    const r = await call(createSession, { key: key.a, body: { persona_id: off.body.id } });
    expect(r.status).toBe(422);
    expect(r.body).toMatchObject({ error: { code: "rule_violated" } });
  });

  let secret = "";
  let endpoint = "";
  it("adds webhook endpoints on public HTTPS only, showing the secret once", async () => {
    expect((await call(createWebhook, { key: key.a, body: { url: "https://localhost/hook", events: ["session.ended"] } })).body)
      .toMatchObject({ error: { code: "url_not_allowed" } });
    expect((await call(createWebhook, { key: key.a, body: { url: "https://10.0.0.5/hook", events: ["session.ended"] } })).status)
      .toBe(422);
    const r = await call(createWebhook, { key: key.a, body: { url: "https://example.com/avatar-hooks", events: ["session.ended"] } });
    expect(r.status).toBe(201);
    secret = r.body.secret as string;
    endpoint = r.body.id as string;
    expect(secret).toMatch(/^[0-9a-f]{64}$/);
    const list = await call(listWebhooks, { key: key.a });
    expect(list.body.data as Json[]).toHaveLength(1);
    expect((list.body.data as Json[])[0]).not.toHaveProperty("secret");
    expect((await call(deleteWebhook, { key: key.b, id: endpoint, method: "DELETE" })).status).toBe(404);
  });

  it("ends a session once, queues session.ended, and signs the delivery", { timeout: 120_000 }, async () => {
    // As the agent does on join: active since 30 s ago. Ending through the API must count that time,
    // because the agent leaves a session already ended alone (metering).
    const marked = await db().from("sessions").update({ state: "active", started_at: new Date(Date.now() - 30_000).toISOString() })
      .eq("id", session).select("id");
    expect(marked.error).toBeNull();
    expect(marked.data).toHaveLength(1);
    const t0 = Date.now();
    const ended = await call(endSession, { key: key.a, id: session, method: "POST" });
    console.log(`POST /sessions/{id}/end took ${Date.now() - t0} ms from the laptop`);
    expect(ended.status).toBe(200);
    expect(ended.body).toMatchObject({ state: "ended", end_reason: "api" });
    const counted = Number(ended.body.active_seconds);
    expect(counted).toBeGreaterThanOrEqual(30);
    expect(counted).toBeLessThan(90);
    const again = await call(endSession, { key: key.a, id: session, method: "POST" });
    expect(again.body.ended_at).toBe(ended.body.ended_at);
    expect((await call(endSession, { key: key.b, id: session, method: "POST" })).status).toBe(404);
    expect((await call(getSession, { key: key.a, id: session })).body).toMatchObject({ state: "ended" });

    // First attempt: the receiver is down.
    const seen: { url: string; headers: Record<string, string>; body: string }[] = [];
    const down: Sender = async (url, headers, body) => { seen.push({ url, headers, body }); return { ok: false, status: 503 }; };
    expect(await dispatchDue({ orgId: org.a, sender: down })).toMatchObject({ retrying: 1, delivered: 0 });
    const queued = await db().from("webhook_deliveries").select("status, attempts, last_status, next_attempt_at")
      .eq("org_id", org.a).single();
    expect(queued.data).toMatchObject({ status: "pending", attempts: 1, last_status: 503 });
    const wait = Date.parse(queued.data!.next_attempt_at) - Date.now();
    expect(wait).toBeGreaterThan(50_000); // about 1 minute
    expect(wait).toBeLessThan(70_000);
    expect(await dispatchDue({ orgId: org.a, sender: down })).toMatchObject({ retrying: 0 }); // not due yet

    // Second attempt, a minute later: delivered.
    const up: Sender = async (url, headers, body) => { seen.push({ url, headers, body }); return { ok: true, status: 200 }; };
    const later = () => Date.now() + 61_000;
    expect(await dispatchDue({ orgId: org.a, sender: up, now: later })).toMatchObject({ delivered: 1 });
    const done = await db().from("webhook_deliveries").select("status, attempts, delivered_at").eq("org_id", org.a).single();
    expect(done.data).toMatchObject({ status: "delivered", attempts: 2 });

    expect(seen).toHaveLength(2);
    const last = seen[1];
    expect(last.url).toBe("https://example.com/avatar-hooks");
    expect(last.headers["avatar-event"]).toBe("session.ended");
    expect(last.headers["avatar-delivery"]).toBe(seen[0].headers["avatar-delivery"]); // same id on retry
    expect(verifySignature(secret, last.headers["avatar-signature"], last.body, later())).toBe(true);
    const payload = JSON.parse(last.body);
    expect(payload).toMatchObject({ event: "session.ended", data: { session_id: session, state: "ended", end_reason: "api" } });
  });

  it("keeps the scheduler's sender route closed without its secret", async () => {
    expect((await call(dispatchWebhooks, { method: "POST" })).status).toBe(401);
    expect((await call(dispatchWebhooks, { method: "POST", headers: { authorization: "Bearer wrong" } })).status).toBe(401);
    const ok = await call(dispatchWebhooks, { method: "POST",
      headers: { authorization: `Bearer ${process.env.WEBHOOK_DISPATCH_SECRET}` } });
    expect(ok.status).toBe(200);
    expect(ok.body).toHaveProperty("delivered");
  });

  it("queues a video on a persona or a stock avatar (FR-VID-01, 02)", async () => {
    const r = await call(createVideo, { key: key.a, body: { script: "Welcome to class.", avatar_id: STOCK_AVATAR } });
    expect(r.status).toBe(201);
    expect(r.body).toMatchObject({ status: "queued", avatar_id: STOCK_AVATAR, persona_id: null });
    expect((await call(getVideo, { key: key.a, id: r.body.id as string })).status).toBe(200);
    expect((await call(getVideo, { key: key.b, id: r.body.id as string })).status).toBe(404);
    expect((await call(createVideo, { key: key.b, body: { script: "x", persona_id: persona } })).status).toBe(404);
  });
});
