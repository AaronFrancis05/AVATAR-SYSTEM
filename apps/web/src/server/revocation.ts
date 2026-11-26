import { createHash } from "node:crypto";
import { db, dbError } from "./db";
import { closeRoom } from "./livekit";

// Finishing a consent revocation (FR-CNS-04 within 10 minutes, FR-AVT-07 derived assets deleted).
// The database disables the likeness at once (revoke_cascade); this closes the live rooms and
// deletes the stored files, then the database certifies it (20261126190000_revocation.sql). It runs
// right after /revoke and again from the every-minute webhook sweep until each consent is done.

export type Certificate = {
  consent_id: string; purpose: string; revoked_at: string; completed_at: string; minutes_taken: number;
  avatars_disabled: number; voices_disabled: number; personas_disabled: number; live_calls_ended: number;
  files_deleted: number; videos_withdrawn: number; provider_voices_to_delete: { provider: string; voice: string }[];
};

type Work = { rooms: string[]; files: string[] };

/** "videos/<path>.mp4" and its captions; "<bucket>/<path>" for anything else. */
function byBucket(refs: string[]): Map<string, string[]> {
  const out = new Map<string, string[]>();
  for (const ref of refs) {
    const [bucket, ...rest] = ref.split("/");
    const path = rest.join("/");
    if (!bucket || !path) continue;
    const list = out.get(bucket) ?? [];
    list.push(path);
    if (bucket === "videos" && path.endsWith(".mp4")) list.push(path.replace(/\.mp4$/, ".vtt"));
    out.set(bucket, list);
  }
  return out;
}

export async function finishRevocation(consentId: string): Promise<Certificate> {
  const work = await db().rpc("revocation_complete", { consent_in: consentId });
  if (work.error) throw dbError(work.error);
  const { rooms, files } = work.data as Work;
  await Promise.all(rooms.map((room) => closeRoom(room)));
  let deleted = 0;
  for (const [bucket, paths] of byBucket(files)) {
    const removed = await db().storage.from(bucket).remove(paths);
    // A missing file is already gone; any other failure stops here so the sweep tries again.
    if (removed.error && !/not.?found/i.test(removed.error.message)) {
      throw new Error(`revocation ${consentId}: deleting from ${bucket} failed: ${removed.error.message}`);
    }
    deleted += removed.data?.length ?? 0;
  }
  const cert = await db().rpc("revocation_confirm", { consent_in: consentId, rooms_closed: rooms.length, files_deleted: deleted });
  if (cert.error) throw dbError(cert.error);
  return cert.data as Certificate;
}

/** Every revoked consent not yet finished. Errors are logged per consent so one cannot block the rest. */
export async function finishPendingRevocations(limit = 20): Promise<{ finished: number; failed: number }> {
  const { data, error } = await db().from("consent_records").select("id").eq("status", "revoked")
    .is("revocation_done_at", null).order("revoked_at").limit(limit);
  if (error) throw dbError(error);
  let finished = 0, failed = 0;
  for (const { id } of data ?? []) {
    try {
      await finishRevocation(id as string);
      finished += 1;
    } catch (e) {
      failed += 1;
      console.error("revocation not finished; the next sweep retries", id, e instanceof Error ? e.message : e);
    }
  }
  return { finished, failed };
}

/** A person's revocation code (from their consent link or card). Null when the code is unknown. */
export async function revokeWithCode(code: string): Promise<Certificate[] | null> {
  const hash = createHash("sha256").update(code.trim()).digest("hex");
  const { data, error } = await db().rpc("revoke_subject", { token_hash_in: hash });
  if (error) throw dbError(error);
  if (!data) return null;
  const consents = (data as { consents: string[] }).consents;
  // Finish now so the person sees the certificate; if this fails the sweep finishes within a minute.
  return Promise.all(consents.map((id) => finishRevocation(id).catch(async () => {
    const row = await db().from("consent_records").select("certificate").eq("id", id).single();
    return (row.data?.certificate ?? { consent_id: id, completed_at: "" }) as Certificate;
  })));
}
