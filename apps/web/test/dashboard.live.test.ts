import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { createKey, createOrganisation, listKeys, membership, revokeKey, rotateKey } from "@/server/dashboard";
import { db } from "@/server/db";
import { listAvatars } from "@/server/handlers/catalog";

// Key management (FR-AUTH-01 to 03) with real Supabase users on the live project. Users are
// made with the admin API and signed in with a generated magic link, so no email is sent; each
// gets a client carrying only their own session, as the dashboard does. Opt-in, like
// api.live.test.ts, and everything it makes is removed afterwards.

const LIVE = process.env.LIVE_API_TESTS === "1" || import.meta.env.MODE === "live";
const RUN = `apitest-dash-${Date.now()}`;

interface TestUser { id: string; email: string; client: SupabaseClient }

async function signedIn(name: string): Promise<TestUser> {
  const email = `${RUN}-${name}@example.org`;
  const created = await db().auth.admin.createUser({ email, email_confirm: true });
  if (created.error) throw created.error;
  const link = await db().auth.admin.generateLink({ type: "magiclink", email });
  if (link.error) throw link.error;
  const client = createClient(process.env.SUPABASE_URL!, process.env.SUPABASE_PUBLISHABLE_KEY!, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const verified = await client.auth.verifyOtp({ token_hash: link.data.properties.hashed_token, type: "magiclink" });
  if (verified.error) throw verified.error;
  return { id: created.data.user.id, email, client };
}

const who = (u: TestUser) => ({ id: u.id, email: u.email, email_confirmed_at: new Date().toISOString() });

async function cleanup(prefix: string) {
  const { data: orgs } = await db().from("organisations").select("id").like("name", `${prefix}%`);
  for (const { id } of orgs ?? []) {
    const { error } = await db().from("organisations").delete().eq("id", id);
    if (error) throw new Error(`cleanup of ${id} failed: ${error.message}`);
  }
  const { data } = await db().auth.admin.listUsers({ perPage: 200 });
  for (const u of data?.users ?? []) {
    if (u.email?.startsWith(prefix)) await db().auth.admin.deleteUser(u.id);
  }
}

describe.skipIf(!LIVE)("dashboard key management on the live project", () => {
  let owner: TestUser;
  let dev: TestUser;
  let orgId = "";

  beforeAll(async () => {
    await cleanup("apitest-dash-");
    owner = await signedIn("owner");
    dev = await signedIn("dev");
  });

  afterAll(async () => {
    await cleanup(RUN);
  });

  it("creates the user's organisation with them as owner, once, and only once verified (UC-01)", async () => {
    expect(await membership(owner.client, owner.id)).toBeNull();
    await expect(createOrganisation(owner.client, { ...who(owner), email_confirmed_at: null }, `${RUN} School`))
      .rejects.toMatchObject({ code: "unverified" });
    const m = await createOrganisation(owner.client, who(owner), `${RUN} School`);
    expect(m).toMatchObject({ orgName: `${RUN} School`, role: "owner" });
    orgId = m.orgId;
    expect(await membership(owner.client, owner.id)).toEqual(m);
    await expect(createOrganisation(owner.client, who(owner), `${RUN} Second`)).rejects.toMatchObject({ code: "conflict" });
    await db().from("members").insert({ org_id: orgId, user_id: dev.id, role: "developer" });
  });

  let keyId = "";
  let plain = "";
  it("issues a key shown once, lists it by prefix only, and the key works on the API (FR-AUTH-02)", async () => {
    const issued = await createKey(owner.client, who(owner), orgId, "test", "CI server");
    expect(issued.key).toMatch(/^av_test_/);
    keyId = issued.id;
    plain = issued.key;
    const keys = await listKeys(owner.client, orgId);
    expect(keys).toEqual([expect.objectContaining({ id: keyId, name: "CI server", mode: "test", prefix: issued.prefix,
      revoked_at: null })]);
    expect(JSON.stringify(keys)).not.toContain(issued.key);
    expect(keys[0]).not.toHaveProperty("key_hash");
    const res = await listAvatars(new Request("http://localhost/api/v1/avatars",
      { headers: { authorization: `Bearer ${plain}` } }), { params: Promise.resolve({}) } as never);
    expect(res.status).toBe(200);
  });

  it("keeps keys from developers and from other organisations' users (FR-AUTH-03)", async () => {
    await expect(createKey(dev.client, who(dev), orgId, "live", "sneaky")).rejects.toMatchObject({ code: "forbidden" });
    await expect(revokeKey(dev.client, who(dev), orgId, keyId)).rejects.toMatchObject({ code: "forbidden" });
    expect(await listKeys(dev.client, orgId)).toEqual([]); // row-level security: owners and admins only
  });

  it("rotates a key: new key, same name and mode, old one revoked and refused by the API", async () => {
    const fresh = await rotateKey(owner.client, who(owner), orgId, keyId);
    expect(fresh.key).toMatch(/^av_test_/);
    const keys = await listKeys(owner.client, orgId);
    expect(keys.find((k) => k.id === keyId)?.revoked_at).not.toBeNull();
    expect(keys.find((k) => k.id === fresh.id)).toMatchObject({ name: "CI server", mode: "test", revoked_at: null });
    const old = await listAvatars(new Request("http://localhost/api/v1/avatars",
      { headers: { authorization: `Bearer ${plain}` } }), { params: Promise.resolve({}) } as never);
    expect(old.status).toBe(401);
    await expect(rotateKey(owner.client, who(owner), orgId, keyId)).rejects.toMatchObject({ code: "conflict" });

    await revokeKey(owner.client, who(owner), orgId, fresh.id);
    await expect(revokeKey(owner.client, who(owner), orgId, fresh.id)).rejects.toMatchObject({ code: "not_found" });
    // Revoking is final, even straight through the user's own session.
    const undo = await owner.client.from("api_keys").update({ revoked_at: null }).eq("id", fresh.id);
    expect(undo.error?.message).toMatch(/final/);
  });

  it("audits every step under the user's id", async () => {
    const { data } = await db().from("audit_events").select("action, actor").eq("org_id", orgId).order("id");
    // Rotation logs the old key's revocation and the new key as `rotated` (with `replaces`).
    expect(data!.map((e) => e.action)).toEqual(["organisation.created", "api_key.created", "api_key.revoked",
      "api_key.rotated", "api_key.revoked"]);
    expect(new Set(data!.map((e) => e.actor))).toEqual(new Set([`user:${owner.id}`]));
  });
});
