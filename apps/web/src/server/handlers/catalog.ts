import { authenticate } from "../auth";
import { db, platformOrgId } from "../db";
import { handle, readQuery } from "../http";
import { page } from "../list";
import { ListQuery } from "../schemas";

// What a persona can be built from: the organisation's own avatars and voices, plus the ready
// part of the stock library (FR-AVT-01, FR-VOC-01). Consent links stay server-side.

export const listAvatars = handle(async (req) => {
  const caller = await authenticate(req);
  const q = readQuery(req, ListQuery);
  const platform = await platformOrgId();
  return page(db().from("avatars").select("id, name, type, status, created_at")
    .or(`org_id.eq.${caller.orgId},and(org_id.eq.${platform},status.eq.ready)`), q, "Avatars");
});

export const listVoices = handle(async (req) => {
  const caller = await authenticate(req);
  const q = readQuery(req, ListQuery);
  const platform = await platformOrgId();
  return page(db().from("voices").select("id, name, language, type, status, created_at")
    .or(`org_id.eq.${caller.orgId},and(org_id.eq.${platform},status.eq.ready)`), q, "Voices");
});
