import { AgentDispatchClient, RoomServiceClient } from "livekit-server-sdk";
import { afterAll, describe, expect, it } from "vitest";
import { env } from "../src/server/env";
import { AGENT_NAME, redispatchAgent } from "../src/server/livekit";

// The talk page's agent retry against the real LiveKit project. It runs only with AGENT_NAME set
// to a name no worker serves, so nothing wakes or is billed (skipped in a plain `pnpm test:live`):
//   AGENT_NAME=avatar-retry-test pnpm exec vitest run --mode live test/retry.live.test.ts
const host = () => env.livekitUrl.replace(/^ws/, "http");
const room = `retry-test-${crypto.randomUUID()}`;

describe.skipIf(AGENT_NAME === "avatar")("agent retry", () => {
  afterAll(async () => {
    await new RoomServiceClient(host(), env.livekitApiKey, env.livekitApiSecret).deleteRoom(room).catch(() => undefined);
  });

  it("leaves one pending dispatch with the session and persona, however often it is asked", async () => {
    await new RoomServiceClient(host(), env.livekitApiKey, env.livekitApiSecret).createRoom({ name: room, emptyTimeout: 60 });
    const o = { sessionId: crypto.randomUUID(), personaId: crypto.randomUUID(), room };
    expect(await redispatchAgent(o)).toBe("dispatched");
    expect(await redispatchAgent(o)).toBe("dispatched");
    const list = await new AgentDispatchClient(host(), env.livekitApiKey, env.livekitApiSecret).listDispatch(room);
    const ours = list.filter((d) => d.agentName === AGENT_NAME);
    expect(ours).toHaveLength(1);
    expect(JSON.parse(ours[0].metadata)).toEqual({ session_id: o.sessionId, persona_id: o.personaId });
  }, 30_000);
});
