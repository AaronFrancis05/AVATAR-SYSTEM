import { createHash } from "node:crypto";
import { authenticate } from "../auth";
import { db, must, platformOrgId } from "../db";
import { ApiError, handle, idParam, json, readBody, readQuery } from "../http";
import { page } from "../list";
import { ListQuery, VideoCreate } from "../schemas";

// Batch video jobs (FR-VID-01 to 03). This queues the job and reports its status; a database
// trigger starts the renderer (infra/modal/video_app.py), which screens the script (FR-SAF-01),
// stores the MP4 and captions in the private `videos` bucket and marks the job completed, firing
// video.completed. A blocked script ends as failed, with the categories in `error`.

const COLUMNS = "id, persona_id, avatar_id, script, status, output_ref, error, ai_label, created_at";
const LINK_SECONDS = 3600;

/** Short-lived links to a completed video and its captions (output_ref is "videos/<path>.mp4"). */
async function links(outputRef: string): Promise<{ download_url?: string; captions_url?: string }> {
  const path = outputRef.replace(/^videos\//, "");
  const bucket = db().storage.from("videos");
  const [video, captions] = await Promise.all([
    bucket.createSignedUrl(path, LINK_SECONDS),
    bucket.createSignedUrl(path.replace(/\.mp4$/, ".vtt"), LINK_SECONDS),
  ]);
  return { download_url: video.data?.signedUrl, captions_url: captions.data?.signedUrl };
}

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
    persona_id: body.persona_id ?? null, avatar_id: body.avatar_id ?? null, ai_label: body.ai_label })
    .select(COLUMNS).single());
  // FR-SAF-04: who asked for which script; the renderer adds the screening verdict and output hash.
  const audit = await db().from("audit_events").insert({ org_id: caller.orgId, actor: `api_key:${caller.keyId}`,
    action: "video.requested", object_type: "video_job", object_id: row.id,
    input_hash: createHash("sha256").update(body.script).digest("hex"),
    details: { persona_id: row.persona_id, avatar_id: row.avatar_id, ai_label: row.ai_label, mode: caller.mode } });
  if (audit.error) throw audit.error;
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
  const row = must(await db().from("video_jobs").select(COLUMNS).eq("id", id).eq("org_id", caller.orgId).maybeSingle(),
    "Video");
  return json(row.status === "completed" && row.output_ref ? { ...row, ...(await links(row.output_ref)) } : row);
});
