import { createClient, type PostgrestError, type SupabaseClient } from "@supabase/supabase-js";
import { env } from "./env";
import { ApiError } from "./http";

let client: SupabaseClient | undefined;

/**
 * The service-role client. API keys are not Supabase users, so row-level security cannot see
 * them; every query through this client must filter by the caller's org_id (see auth.ts).
 * It talks to PostgREST over HTTPS, which also works where Postgres ports are blocked.
 */
export function db(): SupabaseClient {
  client ??= createClient(env.supabaseUrl, env.supabaseSecretKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  return client;
}

/** Turns a database error into the API error a caller should see. */
export function dbError(error: PostgrestError): ApiError {
  switch (error.code) {
    case "23514": // check_violation: consent, persona and session guards in the schema
      return new ApiError(422, "rule_violated", error.message);
    case "23503":
      return new ApiError(422, "invalid_reference", "A referenced object does not exist");
    case "23505":
      return new ApiError(409, "conflict", "That already exists");
    case "22P02":
      return new ApiError(400, "invalid_request", "Malformed identifier");
    case "42501":
      return new ApiError(403, "forbidden", error.message);
    case "PT402": // the month's allowance is used up (20261128090000_metering.sql)
      return new ApiError(402, "allowance_used", error.message);
    default:
      return new ApiError(500, "internal", "Database error", { code: error.code, message: error.message });
  }
}

/** Unwraps a Supabase result, throwing the mapped error; `null` data becomes a 404. */
export function must<T>(result: { data: T; error: PostgrestError | null }, what = "Object"): NonNullable<T> {
  if (result.error) throw dbError(result.error);
  if (result.data === null || result.data === undefined) throw new ApiError(404, "not_found", `${what} not found`);
  return result.data as NonNullable<T>;
}

let platformOrg: string | undefined;

/** The organisation that owns the stock library (supabase/seed.sql). */
export async function platformOrgId(): Promise<string> {
  if (platformOrg) return platformOrg;
  const row = must(await db().from("organisations").select("id").eq("is_platform", true).limit(1).maybeSingle(),
    "Platform organisation");
  platformOrg = row.id as string;
  return platformOrg;
}
