import { authenticate } from "../auth";
import { db, dbError, must } from "../db";
import { env } from "../env";
import { ApiError, defer, handle, idParam, json, readBody, readQuery } from "../http";
import { page } from "../list";
import { clientToken, closeRoom, readClientToken, redispatchAgent, roomName } from "../livekit";
import { ListQuery, SessionCreate } from "../schemas";
import { dispatchDue } from "../webhooks";

// Real-time sessions (FR-RTS-01, FR-AUTH-04, UC-06). One call returns the room URL and a
// short-lived client token; the room and the agent start when the browser joins with it, so
// nothing here waits on LiveKit. The database refuses sessions on a disabled persona or one
// whose consent was revoked (check_session_persona).

const COLUMNS = "id, persona_id, mode, state, room, started_at, ended_at, end_reason, active_seconds, end_user_ref, created_at";
const FINAL = new Set(["ended", "failed"]);

export const createSession = handle(async (req) => {
  const caller = await authenticate(req);
  const body = await readBody(req, SessionCreate);
  if (body.mode === "2d") {
    throw new ApiError(422, "mode_unavailable", "2d mode is not live yet; use 3d");
  }
  if (body.room && body.mode !== "audio_to_video") {
    throw new ApiError(422, "invalid_request", "room is only for audio_to_video sessions; 3d sessions get their own");
  }
  if (body.mode === "audio_to_video") {
    // The customer's own LiveKit agent talks (LiveKit plugin, FR-DEV-02): nothing to dispatch and
    // no token to sign. The session is active from now so ending it meters the call; the database
    // still checks the persona, its consent and the month's allowance (402) on insert.
    const row = must(await db().from("sessions").insert({ org_id: caller.orgId, persona_id: body.persona_id,
      mode: body.mode, end_user_ref: body.end_user_ref ?? null, room: body.room ?? null, state: "active",
      started_at: new Date().toISOString() }).select(COLUMNS).single());
    return json({ ...row, room_url: null, client_token: null, client_token_expires_at: null }, 201);
  }
  // One round trip after the key check: the ID is made here so the row goes in complete, and the
  // token is signed locally. The database refuses a persona that is missing, disabled, revoked or
  // another organisation's with one message for all four (check_session_persona: 422).
  const id = crypto.randomUUID();
  const room = roomName(id);
  const token = await clientToken({ sessionId: id, personaId: body.persona_id, room });
  const row = must(await db().from("sessions").insert({ id, org_id: caller.orgId, persona_id: body.persona_id,
    mode: body.mode, end_user_ref: body.end_user_ref ?? null, room, state: "waiting_for_client" })
    .select(COLUMNS).single());
  return json({ ...row, room_url: env.livekitUrl, client_token: token.token,
    client_token_expires_at: token.expiresAt }, 201);
});

export const listSessions = handle(async (req) => {
  const caller = await authenticate(req);
  const q = readQuery(req, ListQuery);
  return page(db().from("sessions").select(COLUMNS).eq("org_id", caller.orgId), q, "Sessions");
});

export const getSession = handle<{ id: string }>(async (req, ctx) => {
  const caller = await authenticate(req);
  const id = await idParam(ctx, "Session");
  return json(must(await db().from("sessions").select(COLUMNS).eq("id", id).eq("org_id", caller.orgId).maybeSingle(),
    "Session"));
});

/** Ends a session from the customer's server ("end API" in FR-RTS-10). Safe to call twice. */
export const endSession = handle<{ id: string }>(async (req, ctx) => {
  const caller = await authenticate(req);
  const id = await idParam(ctx, "Session");
  const current = must(await db().from("sessions").select(COLUMNS).eq("id", id).eq("org_id", caller.orgId)
    .maybeSingle(), "Session");
  if (FINAL.has(current.state as string)) return json(current);
  // An audio_to_video room is on the customer's own LiveKit project, not ours.
  if (current.room && current.mode !== "audio_to_video") await closeRoom(current.room as string);
  // The agent writes active_seconds only when it ends a session itself, and leaves one already
  // ended alone, so count the time here: from when the agent marked it active to now (metering).
  const now = new Date();
  const started = current.started_at ? new Date(current.started_at as string).getTime() : null;
  const active = started === null ? 0 : Math.round(Math.max(0, now.getTime() - started)) / 1000;
  const { data, error } = await db().from("sessions")
    .update({ state: "ended", ended_at: now.toISOString(), end_reason: "api", active_seconds: active })
    .eq("id", id).eq("org_id", caller.orgId).not("state", "in", "(ended,failed)").select(COLUMNS).maybeSingle();
  if (error) throw dbError(error);
  // The database queued session.ended (sessions_webhook); send it now rather than at the next sweep.
  if (data && env.inlineWebhookDispatch) defer(() => dispatchDue({ orgId: caller.orgId }));
  // Someone else ended it between the read and the update: return what it is now.
  return json(data ?? must(await db().from("sessions").select(COLUMNS).eq("id", id).single(), "Session"));
});

/** How long after a session starts a browser may ask for its agent again. */
export const RETRY_WINDOW_S = 120;
const CORS = { "access-control-allow-origin": "*" };

/**
 * The web SDK's agent retry (FR-RTS-01): a browser whose agent has not joined asks for it again,
 * proving the room is its own with the client token it joined with, as its bearer. No API key
 * reaches the browser. Only for an open 3d session in its first two minutes, so a leaked token
 * cannot keep agents coming; the dispatch is replaced, never doubled (redispatchAgent).
 */
export const retryAgentByToken = handle(async (req) => {
  const bearer = /^Bearer\s+(\S+)$/i.exec(req.headers.get("authorization") ?? "")?.[1];
  const grant = bearer ? await readClientToken(bearer) : null;
  if (!grant) throw new ApiError(401, "unauthorized", "Send the session's client_token as a bearer token");
  const row = must(await db().from("sessions").select("state, room, mode, created_at").eq("id", grant.sessionId)
    .eq("room", grant.room).maybeSingle(), "Session");
  if (FINAL.has(row.state as string) || row.mode !== "3d") throw new ApiError(409, "session_over", "The session is over");
  if (Date.now() - new Date(row.created_at as string).getTime() > RETRY_WINDOW_S * 1000) {
    throw new ApiError(409, "too_late", "The agent can only be asked for again in a session's first two minutes");
  }
  const result = await redispatchAgent(grant);
  return json({ agent: result });
});

/** retryAgentByToken with the CORS header on every answer, errors included. */
export async function retryAgentCors(req: Request): Promise<Response> {
  const res = await retryAgentByToken(req, { params: Promise.resolve({}) });
  for (const [k, v] of Object.entries(CORS)) res.headers.set(k, v);
  return res;
}

/** The CORS preflight for retryAgentByToken: any site may call it, with no cookies. */
export function retryAgentPreflight(): Response {
  return new Response(null, { status: 204, headers: { ...CORS, "access-control-allow-methods": "POST",
    "access-control-allow-headers": "authorization", "access-control-max-age": "600" } });
}
