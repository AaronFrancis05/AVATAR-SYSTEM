import { AccessToken, AgentDispatchClient, RoomAgentDispatch, RoomConfiguration, RoomServiceClient } from "livekit-server-sdk";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { db } from "../src/server/db";
import { env } from "../src/server/env";
import { createPersona } from "../src/server/handlers/personas";
import { retryAgentCors, retryAgentPreflight } from "../src/server/handlers/sessions";
import { issueKey } from "../src/server/keys";
import { AGENT_NAME, clientToken, redispatchAgent, roomName } from "../src/server/livekit";

// Asking for a slow agent again (FR-RTS-01), against the real LiveKit and Supabase projects. It
// runs only with AGENT_NAME set to a name no worker serves, so nothing wakes or is billed
// (skipped in a plain `pnpm test:live`); it writes rows in a throwaway organisation it removes:
//   AGENT_NAME=avatar-retry-test pnpm exec vitest run --mode live test/retry.live.test.ts
const host = () => env.livekitUrl.replace(/^ws/, "http");
const rooms = () => new RoomServiceClient(host(), env.livekitApiKey, env.livekitApiSecret);
const dispatches = async (room: string) =>
  (await new AgentDispatchClient(host(), env.livekitApiKey, env.livekitApiSecret).listDispatch(room))
    .filter((d) => d.agentName === AGENT_NAME);
const STOCK_AVATAR = "a0000000-0000-4000-8000-000000000301";
const STOCK_VOICE = "a0000000-0000-4000-8000-000000000401";
const RUN = `retrytest-${Date.now()}`;
const made: string[] = [];

const ask = async (token?: string) => {
  const r = await retryAgentCors(new Request("http://localhost/api/v1/sessions/retry-agent", { method: "POST",
    headers: token ? { authorization: `Bearer ${token}` } : {} }));
  return { status: r.status, cors: r.headers.get("access-control-allow-origin"), body: await r.json() as Record<string, unknown> };
};

describe.skipIf(AGENT_NAME === "avatar")("agent retry", () => {
  let org = "", persona = "";

  beforeAll(async () => {
    const { data, error } = await db().from("organisations").insert({ name: RUN }).select("id").single();
    if (error) throw error;
    org = data.id;
    const key = (await issueKey(org, "test", "retry test")).key;
    const r = await createPersona(new Request("http://localhost/api/v1/personas", { method: "POST",
      headers: { authorization: `Bearer ${key}`, "content-type": "application/json" },
      body: JSON.stringify({ name: "Retry", avatar_id: STOCK_AVATAR, voice_id: STOCK_VOICE }) }), { params: Promise.resolve({}) } as never);
    persona = ((await r.json()) as { id: string }).id;
  });

  afterAll(async () => {
    for (const room of made) await rooms().deleteRoom(room).catch(() => undefined);
    await db().from("sessions").delete().eq("org_id", org);
    await db().from("organisations").delete().eq("id", org);
  });

  async function session(o: { createdAt?: string; state?: string } = {}) {
    const id = crypto.randomUUID();
    const room = roomName(id);
    made.push(room);
    const { error } = await db().from("sessions").insert({ id, org_id: org, persona_id: persona, mode: "3d", room,
      state: o.state ?? "waiting_for_client", end_user_ref: RUN, ...(o.createdAt ? { created_at: o.createdAt } : {}) });
    if (error) throw error;
    await rooms().createRoom({ name: room, emptyTimeout: 60 });
    return { id, room, token: (await clientToken({ sessionId: id, personaId: persona, room })).token };
  }

  it("leaves one pending dispatch with the session and persona, however often it is asked", async () => {
    const room = `retry-test-${crypto.randomUUID()}`;
    made.push(room);
    await rooms().createRoom({ name: room, emptyTimeout: 60 });
    const o = { sessionId: crypto.randomUUID(), personaId: crypto.randomUUID(), room };
    expect(await redispatchAgent(o)).toBe("dispatched");
    expect(await redispatchAgent(o)).toBe("dispatched");
    const ours = await dispatches(room);
    expect(ours).toHaveLength(1);
    expect(JSON.parse(ours[0].metadata)).toEqual({ session_id: o.sessionId, persona_id: o.personaId });
  }, 30_000);

  it("takes the client token as proof of the room, from any site", async () => {
    const s = await session();
    const first = await ask(s.token);
    expect(first).toMatchObject({ status: 200, cors: "*", body: { agent: "dispatched" } });
    expect((await ask(s.token)).status).toBe(200);
    const ours = await dispatches(s.room);
    expect(ours).toHaveLength(1);
    expect(JSON.parse(ours[0].metadata)).toEqual({ session_id: s.id, persona_id: persona });
    const pre = retryAgentPreflight();
    expect(pre.status).toBe(204);
    expect(pre.headers.get("access-control-allow-headers")).toBe("authorization");
  }, 30_000);

  it("refuses no token, a garbled one and one signed with another secret", async () => {
    const s = await session();
    expect((await ask()).status).toBe(401);
    expect((await ask("not.a.token")).status).toBe(401);
    const forged = new AccessToken(env.livekitApiKey, "x".repeat(40), { identity: "end-user", ttl: 600 });
    forged.addGrant({ room: s.room, roomJoin: true });
    forged.roomConfig = new RoomConfiguration({ agents: [new RoomAgentDispatch({ agentName: AGENT_NAME,
      metadata: JSON.stringify({ session_id: s.id, persona_id: persona }) })] });
    const r = await ask(await forged.toJwt());
    expect(r).toMatchObject({ status: 401, cors: "*", body: { error: { code: "unauthorized" } } });
    expect(await dispatches(s.room)).toHaveLength(0);
  }, 30_000);

  it("does nothing for an ended session or one past its first two minutes", async () => {
    const ended = await session({ state: "ended" });
    expect(await ask(ended.token)).toMatchObject({ status: 409, body: { error: { code: "session_over" } } });
    const old = await session({ createdAt: new Date(Date.now() - 5 * 60_000).toISOString() });
    expect(await ask(old.token)).toMatchObject({ status: 409, body: { error: { code: "too_late" } } });
    expect(await dispatches(ended.room)).toHaveLength(0);
    expect(await dispatches(old.room)).toHaveLength(0);
  }, 30_000);
});
