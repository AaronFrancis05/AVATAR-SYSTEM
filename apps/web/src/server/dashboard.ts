import type { SupabaseClient } from "@supabase/supabase-js";
import { z } from "zod";
import { db, dbError, must } from "./db";
import { ApiError } from "./http";
import { issueKey, type KeyMode } from "./keys";

// Dashboard operations (FR-AUTH-01 to 03). `user` is a client carrying the signed-in user's own
// session, so reads and the revoke go through row-level security; only what the policies keep
// from users on purpose (creating organisations and keys, the audit log) uses the service role,
// after the role check here.

export type UserDb = SupabaseClient;
export interface DashboardUser {
  id: string;
  email?: string;
  email_confirmed_at?: string | null;
}

export const KEY_ADMIN_ROLES = ["owner", "admin"] as const;

export interface Membership {
  orgId: string;
  orgName: string;
  role: string;
}

export interface KeyRow {
  id: string;
  mode: KeyMode;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export const OrgName = z.string().trim().min(1, "Enter a name").max(200, "Use 200 characters or fewer");
export const KeyName = z.string().trim().max(100, "Use 100 characters or fewer");
export const KeyModeIn = z.enum(["test", "live"]);

async function audit(orgId: string, user: DashboardUser, action: string, objectType: string, objectId: string,
  details: Record<string, unknown> = {}): Promise<void> {
  const { error } = await db().rpc("audit", { org: orgId, actor: `user:${user.id}`, action, object_type: objectType,
    object_id: objectId, details });
  if (error) throw dbError(error);
}

/** The user's organisation. One per user in v1.0; teams and invites come with dashboard v0. */
export async function membership(user: UserDb, userId: string): Promise<Membership | null> {
  const { data, error } = await user.from("members").select("org_id, role, organisations (name)")
    .eq("user_id", userId).order("created_at").limit(1).maybeSingle();
  if (error) throw dbError(error);
  if (!data) return null;
  const org = data.organisations as unknown as { name: string } | null;
  return { orgId: data.org_id as string, orgName: org?.name ?? "", role: data.role as string };
}

/** Sign-up's last step (UC-01): the verified user's organisation, with them as owner. */
export async function createOrganisation(user: UserDb, who: DashboardUser, name: string): Promise<Membership> {
  if (!who.email_confirmed_at) throw new ApiError(403, "unverified", "Verify your email address first");
  if (await membership(user, who.id)) throw new ApiError(409, "conflict", "You already have an organisation");
  const orgName = OrgName.parse(name);
  const org = must(await db().from("organisations").insert({ name: orgName, billing_email: who.email ?? null })
    .select("id").single());
  const { error } = await db().from("members").insert({ org_id: org.id, user_id: who.id, role: "owner" });
  if (error) {
    await db().from("organisations").delete().eq("id", org.id);
    throw dbError(error);
  }
  await audit(org.id as string, who, "organisation.created", "organisation", org.id as string);
  return { orgId: org.id as string, orgName, role: "owner" };
}

async function requireKeyAdmin(user: UserDb, who: DashboardUser, orgId: string): Promise<void> {
  const { data, error } = await user.from("members").select("role").eq("org_id", orgId).eq("user_id", who.id)
    .maybeSingle();
  if (error) throw dbError(error);
  if (!data || !(KEY_ADMIN_ROLES as readonly string[]).includes(data.role as string)) {
    throw new ApiError(403, "forbidden", "Only owners and admins manage API keys");
  }
}

export async function listKeys(user: UserDb, orgId: string): Promise<KeyRow[]> {
  const { data, error } = await user.from("api_keys")
    .select("id, mode, name, prefix, created_at, last_used_at, revoked_at")
    .eq("org_id", orgId).order("created_at", { ascending: false });
  if (error) throw dbError(error);
  return (data ?? []) as KeyRow[];
}

/** Issues a key (FR-AUTH-02). The full key is in the return value only; it is never stored. */
export async function createKey(user: UserDb, who: DashboardUser, orgId: string, mode: KeyMode, name: string)
  : Promise<{ id: string; key: string; prefix: string }> {
  await requireKeyAdmin(user, who, orgId);
  const issued = await issueKey(orgId, KeyModeIn.parse(mode), KeyName.parse(name));
  await audit(orgId, who, "api_key.created", "api_key", issued.id, { mode, prefix: issued.prefix });
  return issued;
}

/** Revokes through the user's own session, so the row-level policy is the final check. */
export async function revokeKey(user: UserDb, who: DashboardUser, orgId: string, keyId: string): Promise<void> {
  await requireKeyAdmin(user, who, orgId);
  const { data, error } = await user.from("api_keys").update({ revoked_at: new Date().toISOString() })
    .eq("id", keyId).eq("org_id", orgId).is("revoked_at", null).select("id, prefix");
  if (error) throw dbError(error);
  if (!data?.length) throw new ApiError(404, "not_found", "No active key with that ID");
  await audit(orgId, who, "api_key.revoked", "api_key", keyId, { prefix: data[0].prefix });
}

/** Rotation (FR-AUTH-02): a new key with the same mode and name, then the old one revoked. */
export async function rotateKey(user: UserDb, who: DashboardUser, orgId: string, keyId: string)
  : Promise<{ id: string; key: string; prefix: string }> {
  await requireKeyAdmin(user, who, orgId);
  const old = must(await user.from("api_keys").select("mode, name, revoked_at").eq("id", keyId).eq("org_id", orgId)
    .maybeSingle(), "API key");
  if (old.revoked_at) throw new ApiError(409, "conflict", "That key is already revoked");
  const issued = await issueKey(orgId, old.mode as KeyMode, old.name as string);
  await revokeKey(user, who, orgId, keyId);
  await audit(orgId, who, "api_key.rotated", "api_key", issued.id, { replaces: keyId, prefix: issued.prefix });
  return issued;
}
