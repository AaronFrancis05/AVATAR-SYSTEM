import { db, dbError } from "./db";
import { ApiError, setRateHeaders } from "./http";
import { hashKey, isKeyShape, type KeyMode } from "./keys";

export interface Caller {
  orgId: string;
  keyId: string;
  mode: KeyMode;
}

/** Requests per key per minute. One limit for now; per-plan limits come with billing. */
export const RATE_LIMIT = 120;
export const RATE_WINDOW_S = 60;

const UNAUTHORISED = () => new ApiError(401, "unauthorized",
  "Send a valid API key as `Authorization: Bearer av_test_…` or `av_live_…`");

/**
 * Resolves the bearer API key to its organisation and counts the request against the key's
 * limit, in one database call (api_authenticate). Every handler scopes queries by `orgId`.
 */
export async function authenticate(req: Request): Promise<Caller> {
  const match = /^Bearer\s+(\S+)$/i.exec(req.headers.get("authorization") ?? "");
  if (!match || !isKeyShape(match[1])) throw UNAUTHORISED();
  const { data, error } = await db().rpc("api_authenticate",
    { key_hash_in: hashKey(match[1]), limit_in: RATE_LIMIT, window_s: RATE_WINDOW_S });
  if (error) throw dbError(error);
  const row = (data as { key_id: string; org_id: string; mode: KeyMode; hits: number; limit_per_window: number;
    reset_at: string }[] | null)?.[0];
  if (!row) throw UNAUTHORISED();
  const resetS = Math.max(0, Math.ceil((Date.parse(row.reset_at) - Date.now()) / 1000));
  setRateHeaders(req, { limit: row.limit_per_window, remaining: Math.max(0, row.limit_per_window - row.hits), resetS });
  if (row.hits > row.limit_per_window) {
    throw new ApiError(429, "rate_limited", `Too many requests: ${row.limit_per_window} a minute per key. Retry in ${resetS} s`);
  }
  return { orgId: row.org_id, keyId: row.key_id, mode: row.mode };
}
