"use server";

import { z } from "zod";
import { membership } from "@/server/dashboard";
import { db } from "@/server/db";
import { env } from "@/server/env";
import { clientToken, closeRoom, redispatchAgent, roomName } from "@/server/livekit";
import { requireUser } from "@/server/session";

// Live talk from the dashboard (FR-RTS-01, UC-06): the signed-in member starts a session on one of
// their organisation's personas, as POST /api/v1/sessions does for an API key. The browser gets a
// token for one room that dispatches the agent with the session and persona; no key is involved.

export type TalkStart =
  | { ok: true; sessionId: string; url: string; token: string; room: string }
  | { ok: false; error: string };

const Id = z.string().uuid();
const FINAL = ["ended", "failed"];

export async function startTalk(personaId: string): Promise<TalkStart> {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  if (!m) return { ok: false, error: "Set up your workspace first." };
  const persona = Id.safeParse(personaId);
  if (!persona.success) return { ok: false, error: "That avatar does not exist." };
  // Read through the member's own session, so row-level security decides they may see it.
  const { data: row } = await user.from("personas").select("id").eq("id", persona.data).eq("org_id", m.orgId).maybeSingle();
  if (!row) return { ok: false, error: "That avatar does not exist." };

  const id = crypto.randomUUID();
  const room = roomName(id);
  const token = await clientToken({ sessionId: id, personaId: persona.data, room });
  const { error } = await db().from("sessions").insert({
    id, org_id: m.orgId, persona_id: persona.data, mode: "3d", room, state: "waiting_for_client",
    end_user_ref: `dashboard:${who.id}`,
  });
  if (error) {
    // check_session_persona: the persona is disabled, or its consent was revoked.
    if (error.code === "23514") return { ok: false, error: "This avatar is turned off, so it cannot talk." };
    // The month's free live minutes are used up (metering, FR-BIL-02).
    if (error.code === "PT402") return { ok: false, error: `${error.message}. Usage resets on the 1st; see Usage.` };
    return { ok: false, error: "Live talk could not start. Try again." };
  }
  return { ok: true, sessionId: id, url: env.livekitUrl, token: token.token, room };
}

/**
 * The agent has not joined a dashboard session in time: ask for it once more in the same room,
 * so the call, the session and its metering stay as they are. False when the session is not the
 * member's, is over, or LiveKit could not be reached; the page then waits out its own timer.
 */
export async function retryAgent(sessionId: string): Promise<boolean> {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  const id = Id.safeParse(sessionId);
  if (!m || !id.success) return false;
  const { data } = await db().from("sessions").select("room, state, persona_id").eq("id", id.data).eq("org_id", m.orgId)
    .eq("end_user_ref", `dashboard:${who.id}`).maybeSingle();
  if (!data?.room || !data.persona_id || FINAL.includes(data.state as string)) return false;
  try {
    const r = await redispatchAgent({ sessionId: id.data, personaId: data.persona_id as string, room: data.room as string });
    console.info("agent retry", id.data, r);
    return true;
  } catch (e) {
    console.warn("agent retry failed", id.data, e instanceof Error ? e.message : e);
    return false;
  }
}

/** Ends a dashboard session (the member pressed End or left the page). Safe to call twice. */
export async function endTalk(sessionId: string): Promise<void> {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  const id = Id.safeParse(sessionId);
  if (!m || !id.success) return;
  const { data } = await db().from("sessions").select("room, state, started_at").eq("id", id.data).eq("org_id", m.orgId)
    .eq("end_user_ref", `dashboard:${who.id}`).maybeSingle();
  if (!data || FINAL.includes(data.state as string)) return;
  // The agent writes active_seconds only when it ends the session itself, and leaves a session
  // already ended alone, so count the time here: from when the agent marked it active to now.
  const now = new Date();
  const active = data.started_at ? Math.max(0, (now.getTime() - new Date(data.started_at as string).getTime()) / 1000) : 0;
  await db().from("sessions").update({ state: "ended", ended_at: now.toISOString(), end_reason: "client",
    active_seconds: Math.round(active * 1000) / 1000 }).eq("id", id.data).not("state", "in", "(ended,failed)");
  // Then close the room, which can take up to 5 s; the session is already recorded as ended.
  if (data.room) await closeRoom(data.room as string);
}
