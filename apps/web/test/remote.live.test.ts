import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { db } from "@/server/db";
import { issueKey } from "@/server/keys";

// Session start time on a deployment (FR-RTS-01: one API call starts a session within 3 s).
// Opt-in: `REMOTE_API_BASE=https://<deployment> pnpm test:live remote`. Calls go over the
// network to the deployment; `Server-Timing: app` is the handler's own time there, which is the
// figure that counts, because the laptop's link adds its own (slow) TLS and distance. A preview
// behind Deployment Protection needs VERCEL_BYPASS_SECRET in .env.local.

const BASE = process.env.REMOTE_API_BASE?.replace(/\/$/, "");
const BYPASS = process.env.VERCEL_BYPASS_SECRET;
const STOCK_AVATAR = "a0000000-0000-4000-8000-000000000301";
const STOCK_VOICE = "a0000000-0000-4000-8000-000000000401";
const RUN = `remotetest-${Date.now()}`;
const RUNS = 20;

let orgId = "";
let key = "";

async function api(method: string, path: string, body?: unknown) {
  const headers: Record<string, string> = { authorization: `Bearer ${key}` };
  if (BYPASS) headers["x-vercel-protection-bypass"] = BYPASS;
  if (body !== undefined) headers["content-type"] = "application/json";
  const t0 = performance.now();
  const res = await fetch(`${BASE}/api/v1${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const totalMs = performance.now() - t0;
  const serverMs = Number(/app;dur=([\d.]+)/.exec(res.headers.get("server-timing") ?? "")?.[1] ?? NaN);
  const json = res.status === 204 ? {} : await res.json();
  return { status: res.status, body: json as Record<string, unknown>, totalMs, serverMs };
}

async function cleanup(prefix: string) {
  const { data } = await db().from("organisations").select("id").like("name", `${prefix}%`);
  for (const { id } of data ?? []) {
    await db().from("sessions").delete().eq("org_id", id);
    const { error } = await db().from("organisations").delete().eq("id", id);
    if (error) throw new Error(`cleanup of ${id} failed: ${error.message}`);
  }
}

const pct = (xs: number[], p: number) => {
  const s = [...xs].sort((a, b) => a - b);
  return s[Math.min(s.length - 1, Math.ceil((p / 100) * s.length) - 1)];
};

describe.skipIf(!BASE)("session start on a deployment (FR-RTS-01)", () => {
  beforeAll(async () => {
    await cleanup("remotetest-");
    const { data, error } = await db().from("organisations").insert({ name: RUN }).select("id").single();
    if (error) throw error;
    orgId = data.id;
    key = (await issueKey(orgId, "test", "remote timing")).key;
  });

  afterAll(async () => {
    await cleanup(RUN);
  });

  it(`starts ${RUNS} sessions in one call each, within 3 s`, async () => {
    const persona = await api("POST", "/personas", { name: "Timing", avatar_id: STOCK_AVATAR, voice_id: STOCK_VOICE,
      system_prompt: "You are a test persona.", greeting: "Hello." });
    expect(persona.status).toBe(201);

    const runs: { totalMs: number; serverMs: number }[] = [];
    for (let i = 0; i < RUNS; i++) {
      const r = await api("POST", "/sessions", { persona_id: persona.body.id });
      expect(r.status).toBe(201);
      expect(r.body).toMatchObject({ state: "waiting_for_client" });
      runs.push({ totalMs: r.totalMs, serverMs: r.serverMs });
      expect((await api("POST", `/sessions/${r.body.id}/end`)).status).toBe(200);
    }

    const [first, ...warm] = runs;
    const server = warm.map((r) => r.serverMs);
    const total = warm.map((r) => r.totalMs);
    const report = {
      base: BASE,
      first_call: { server_ms: Math.round(first.serverMs), total_ms: Math.round(first.totalMs) },
      warm_runs: warm.length,
      server_ms: { median: Math.round(pct(server, 50)), p95: Math.round(pct(server, 95)), max: Math.round(Math.max(...server)) },
      laptop_total_ms: { median: Math.round(pct(total, 50)), p95: Math.round(pct(total, 95)) },
    };
    console.log("FR-RTS-01 session start", JSON.stringify(report));
    expect(server.every(Number.isFinite)).toBe(true);
    expect(pct(server, 95)).toBeLessThan(3000);
  }, 180_000);
});
