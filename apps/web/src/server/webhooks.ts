import { createHmac, timingSafeEqual } from "node:crypto";
import https from "node:https";
import { db, dbError } from "./db";
import { publicLookup } from "./public-url";

// Webhook sender (docs/architecture.md: HMAC-signed avatar.ready, video.completed,
// session.ended, consent.revoked). The database queues deliveries (queue_webhook); this sends
// them. Delivery is at least once: receivers dedupe on the `Avatar-Delivery` header.
//
// Signature, as receivers verify it:
//   Avatar-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256(secret, "<t>.<raw body>")>
// and reject a `t` more than 5 minutes from their clock.

/** Minutes to wait after each failed attempt; after the last one the delivery is failed. */
export const RETRY_MINUTES = [1, 5, 30, 120, 480] as const;
export const MAX_ATTEMPTS = RETRY_MINUTES.length + 1;
export const ATTEMPT_TIMEOUT_MS = 5000;
const CLAIM_MS = 2 * 60_000;

export function sign(secret: string, timestamp: number, body: string): string {
  return createHmac("sha256", secret).update(`${timestamp}.${body}`, "utf8").digest("hex");
}

export function signatureHeader(secret: string, body: string, now = Date.now()): string {
  const t = Math.floor(now / 1000);
  return `t=${t},v1=${sign(secret, t, body)}`;
}

/** What a receiver runs; here for tests and for the API docs' example. */
export function verifySignature(secret: string, header: string, body: string, now = Date.now(), toleranceS = 300): boolean {
  const parts = Object.fromEntries(header.split(",").map((p) => p.split("=", 2) as [string, string]));
  const t = Number(parts.t);
  if (!Number.isInteger(t) || !parts.v1 || Math.abs(now / 1000 - t) > toleranceS) return false;
  const expected = Buffer.from(sign(secret, t, body), "hex");
  const given = Buffer.from(parts.v1, "hex");
  return given.length === expected.length && timingSafeEqual(given, expected);
}

export interface SendResult {
  ok: boolean;
  status?: number;
  error?: string;
}
export type Sender = (url: string, headers: Record<string, string>, body: string) => Promise<SendResult>;

/** One HTTPS POST: public addresses only, no redirects followed, 5 s for the whole attempt. */
export const send: Sender = (url, headers, body) =>
  new Promise((resolve) => {
    let target: URL;
    try {
      target = new URL(url);
    } catch {
      return resolve({ ok: false, error: "invalid URL" });
    }
    if (target.protocol !== "https:") return resolve({ ok: false, error: "not https" });
    const req = https.request(target, {
      method: "POST",
      lookup: publicLookup,
      headers: { ...headers, "content-type": "application/json", "content-length": Buffer.byteLength(body),
        "user-agent": "AvatarPlatform-Webhooks/1" },
    }, (res) => {
      res.resume();
      res.on("end", () => {
        clearTimeout(timer);
        const status = res.statusCode ?? 0;
        resolve({ ok: status >= 200 && status < 300, status });
      });
    });
    const timer = setTimeout(() => req.destroy(new Error(`timed out after ${ATTEMPT_TIMEOUT_MS} ms`)), ATTEMPT_TIMEOUT_MS);
    req.on("error", (e) => {
      clearTimeout(timer);
      resolve({ ok: false, error: e.message });
    });
    req.end(body);
  });

interface DueDelivery {
  id: number;
  org_id: string;
  event: string;
  payload: unknown;
  attempts: number;
  next_attempt_at: string;
  created_at: string;
  webhook_endpoints: { url: string; secret: string; enabled: boolean } | null;
}

export interface DispatchSummary {
  delivered: number;
  retrying: number;
  failed: number;
  skipped: number;
}

/**
 * Sends every delivery that is due, oldest first. Each is claimed before sending (its next
 * attempt pushed 2 minutes out, conditional on nobody else having moved it), so two senders
 * running at once do not both send it.
 */
export async function dispatchDue(o: { orgId?: string; limit?: number; sender?: Sender; now?: () => number } = {}): Promise<DispatchSummary> {
  const now = o.now ?? Date.now;
  const sender = o.sender ?? send;
  const summary: DispatchSummary = { delivered: 0, retrying: 0, failed: 0, skipped: 0 };
  let query = db().from("webhook_deliveries")
    .select("id, org_id, event, payload, attempts, next_attempt_at, created_at, webhook_endpoints (url, secret, enabled)")
    .eq("status", "pending").lte("next_attempt_at", new Date(now()).toISOString())
    .order("next_attempt_at").limit(o.limit ?? 20);
  if (o.orgId) query = query.eq("org_id", o.orgId);
  const { data, error } = await query.overrideTypes<DueDelivery[], { merge: false }>();
  if (error) throw dbError(error);

  for (const d of data ?? []) {
    const claimed = await db().from("webhook_deliveries")
      .update({ next_attempt_at: new Date(now() + CLAIM_MS).toISOString() })
      .eq("id", d.id).eq("status", "pending").eq("next_attempt_at", d.next_attempt_at).select("id");
    if (claimed.error) throw dbError(claimed.error);
    if (!claimed.data?.length) {
      summary.skipped++;
      continue;
    }
    const endpoint = d.webhook_endpoints;
    if (!endpoint?.enabled) {
      await finish(d.id, { status: "failed", attempts: d.attempts, last_error: "endpoint disabled" });
      summary.failed++;
      continue;
    }
    const body = JSON.stringify({ id: `whd_${d.id}`, event: d.event, created_at: d.created_at, data: d.payload });
    const result = await sender(endpoint.url, {
      "avatar-event": d.event,
      "avatar-delivery": `whd_${d.id}`,
      "avatar-signature": signatureHeader(endpoint.secret, body, now()),
    }, body);
    const attempts = d.attempts + 1;
    const last = { last_status: result.status ?? null, last_error: result.error?.slice(0, 500) ?? null };
    if (result.ok) {
      await finish(d.id, { status: "delivered", attempts, delivered_at: new Date(now()).toISOString(), ...last });
      summary.delivered++;
    } else if (attempts >= MAX_ATTEMPTS) {
      await finish(d.id, { status: "failed", attempts, ...last });
      summary.failed++;
    } else {
      const wait = RETRY_MINUTES[attempts - 1] * 60_000;
      await finish(d.id, { attempts, next_attempt_at: new Date(now() + wait).toISOString(), ...last });
      summary.retrying++;
    }
  }
  return summary;
}

async function finish(id: number, fields: Record<string, unknown>): Promise<void> {
  const { error } = await db().from("webhook_deliveries").update(fields).eq("id", id);
  if (error) throw dbError(error);
}
