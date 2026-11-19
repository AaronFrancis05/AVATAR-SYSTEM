import { authenticate } from "../auth";
import { db, must, platformOrgId } from "../db";
import { ApiError, handle, idParam, json, readBody, readQuery } from "../http";
import { page } from "../list";
import { ListQuery, VideoCreate } from "../schemas";

// Batch video jobs (FR-VID-01, 02). This queues the job and reports its status; the renderer
// that picks jobs up is the Day 4 step, and it fires video.completed when one finishes.

const COLUMNS = "id, persona_id, avatar_id, script, status, output_ref, created_at";

export const createVideo = handle(async (req) => {
  const caller = await authenticate(req);
  const body = await readBody(req, VideoCreate);
  if (body.persona_id) {
    const persona = must(await db().from("personas").select("status").eq("id", body.persona_id)
      .eq("org_id", caller.orgId).maybeSingle(), "Persona");
    if (persona.status !== "active") throw new ApiError(422, "rule_violated", "The persona is disabled");
  } else {
    const platform = await platformOrgId();
    const avatar = must(await db().from("avatars").select("org_id, status").eq("id", body.avatar_id!)
      .in("org_id", [caller.orgId, platform]).maybeSingle(), "Avatar");
    if (avatar.status !== "ready") throw new ApiError(422, "rule_violated", "The avatar is not ready");
  }
  const row = must(await db().from("video_jobs").insert({ org_id: caller.orgId, script: body.script,
    persona_id: body.persona_id ?? null, avatar_id: body.avatar_id ?? null }).select(COLUMNS).single());
  return json(row, 201);
});

export const listVideos = handle(async (req) => {
  const caller = await authenticate(req);
  const q = readQuery(req, ListQuery);
  return page(db().from("video_jobs").select(COLUMNS).eq("org_id", caller.orgId), q, "Videos");
});

export const getVideo = handle<{ id: string }>(async (req, ctx) => {
  const caller = await authenticate(req);
  const id = await idParam(ctx, "Video");
  return json(must(await db().from("video_jobs").select(COLUMNS).eq("id", id).eq("org_id", caller.orgId).maybeSingle(),
    "Video"));
});
