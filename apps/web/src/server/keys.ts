import { createHash, randomBytes } from "node:crypto";
import { db, must } from "./db";

// API keys (FR-AUTH-02): `av_test_` or `av_live_` and 32 random characters (192 bits). Only the
// SHA-256 hash and a short prefix are stored, so a key is shown once and cannot be recovered.

export type KeyMode = "test" | "live";

const SHAPE = /^av_(test|live)_[A-Za-z0-9_-]{32}$/;

export function isKeyShape(key: string): boolean {
  return SHAPE.test(key);
}

export function hashKey(key: string): string {
  return createHash("sha256").update(key, "utf8").digest("hex");
}

export function newKey(mode: KeyMode): { key: string; prefix: string; hash: string } {
  const key = `av_${mode}_${randomBytes(24).toString("base64url")}`;
  return { key, prefix: key.slice(0, 12), hash: hashKey(key) };
}

/** Creates a key for an organisation and returns it in full, the only time it exists in clear. */
export async function issueKey(orgId: string, mode: KeyMode, name = ""): Promise<{ id: string; key: string; prefix: string }> {
  const { key, prefix, hash } = newKey(mode);
  const row = must(await db().from("api_keys").insert({ org_id: orgId, mode, name, prefix, key_hash: hash })
    .select("id").single());
  return { id: row.id as string, key, prefix };
}
