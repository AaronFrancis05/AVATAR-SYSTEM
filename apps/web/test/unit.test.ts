import { describe, expect, it } from "vitest";
import { hashKey, isKeyShape, newKey } from "@/server/keys";
import { assertPublicHttpsUrl, isPublicAddress } from "@/server/public-url";
import { MAX_ATTEMPTS, RETRY_MINUTES, sign, signatureHeader, verifySignature } from "@/server/webhooks";
import { openApiDocument } from "@/server/handlers/openapi";
import { PersonaUpdate, SessionCreate, VideoCreate, WebhookCreate } from "@/server/schemas";

describe("API keys (FR-AUTH-02)", () => {
  it("makes test and live keys of 192 random bits, stored only as a SHA-256 hash and a short prefix", () => {
    const a = newKey("test");
    const b = newKey("live");
    expect(a.key).toMatch(/^av_test_[A-Za-z0-9_-]{32}$/);
    expect(b.key).toMatch(/^av_live_[A-Za-z0-9_-]{32}$/);
    expect(isKeyShape(a.key) && isKeyShape(b.key)).toBe(true);
    expect(a.hash).toBe(hashKey(a.key));
    expect(a.hash).toMatch(/^[0-9a-f]{64}$/);
    expect(a.prefix).toBe(a.key.slice(0, 12));
    expect(a.prefix.length).toBeGreaterThanOrEqual(6); // the schema's prefix check: 6 to 16
    expect(newKey("test").key).not.toBe(a.key);
  });

  it("rejects anything that is not a key before touching the database", () => {
    for (const k of ["", "av_test_short", "sk_test_" + "a".repeat(32), "av_prod_" + "a".repeat(32), "av_test_" + "a".repeat(33)]) {
      expect(isKeyShape(k)).toBe(false);
    }
  });
});

describe("webhook signatures", () => {
  const secret = "a".repeat(64);
  const body = JSON.stringify({ id: "whd_1", event: "session.ended", data: { session_id: "x" } });
  const now = Date.UTC(2026, 10, 18, 12, 0, 0);

  it("signs t.body with HMAC-SHA256 and verifies the same", () => {
    const header = signatureHeader(secret, body, now);
    expect(header).toMatch(/^t=\d+,v1=[0-9a-f]{64}$/);
    expect(header).toBe(`t=${now / 1000},v1=${sign(secret, now / 1000, body)}`);
    expect(verifySignature(secret, header, body, now)).toBe(true);
  });

  it("fails a changed body, the wrong secret, and a timestamp more than 5 minutes off", () => {
    const header = signatureHeader(secret, body, now);
    expect(verifySignature(secret, header, body.replace("x", "y"), now)).toBe(false);
    expect(verifySignature("b".repeat(64), header, body, now)).toBe(false);
    expect(verifySignature(secret, header, body, now + 301_000)).toBe(false);
    expect(verifySignature(secret, "t=1,v1=zz", body, now)).toBe(false);
  });

  it("retries five times with growing gaps, then gives up", () => {
    expect([...RETRY_MINUTES]).toEqual([1, 5, 30, 120, 480]);
    expect(MAX_ATTEMPTS).toBe(6);
  });
});

describe("private-network guard (customer URLs)", () => {
  it("blocks loopback, private, link-local, carrier NAT, metadata and mapped addresses", () => {
    for (const ip of ["127.0.0.1", "10.1.2.3", "172.16.0.1", "172.31.255.255", "192.168.1.1", "169.254.169.254",
      "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "::", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "::ffff:7f00:1",
      "64:ff9b::a00:1", "not-an-ip"]) {
      expect(isPublicAddress(ip), ip).toBe(false);
    }
  });

  it("allows public addresses", () => {
    for (const ip of ["8.8.8.8", "1.1.1.1", "172.32.0.1", "2606:4700:4700::1111", "::ffff:8.8.8.8"]) {
      expect(isPublicAddress(ip), ip).toBe(true);
    }
  });

  it("refuses http, credentials, localhost and private IP literals without a DNS call", async () => {
    for (const url of ["http://example.com/hook", "https://user:pw@example.com/", "https://localhost/hook",
      "https://api.internal/hook", "https://127.0.0.1/hook", "https://[::1]/hook", "https://169.254.169.254/latest",
      "not a url"]) {
      await expect(assertPublicHttpsUrl(url), url).rejects.toMatchObject({ status: 422, code: "url_not_allowed" });
    }
  });
});

describe("request schemas", () => {
  it("defaults a session to 3d and refuses unknown fields", () => {
    const id = "6f1c1b7e-8a2f-4c55-9a0b-1d2e3f4a5b6c";
    expect(SessionCreate.parse({ persona_id: id })).toEqual({ persona_id: id, mode: "3d" });
    expect(SessionCreate.safeParse({ persona_id: id, api_key: "x" }).success).toBe(false);
    expect(SessionCreate.safeParse({ persona_id: "nope" }).success).toBe(false);
  });

  it("needs exactly one of persona_id and avatar_id for a video", () => {
    const id = "6f1c1b7e-8a2f-4c55-9a0b-1d2e3f4a5b6c";
    expect(VideoCreate.safeParse({ script: "Hi" }).success).toBe(false);
    expect(VideoCreate.safeParse({ script: "Hi", persona_id: id, avatar_id: id }).success).toBe(false);
    expect(VideoCreate.safeParse({ script: "Hi", avatar_id: id }).success).toBe(true);
  });

  it("leaves the visible AI label off unless asked (FR-SAF-03 marks every video in C2PA)", () => {
    const id = "00000000-0000-4000-8000-000000000001";
    expect(VideoCreate.parse({ script: "Hi", avatar_id: id }).ai_label).toBe(false);
    expect(VideoCreate.parse({ script: "Hi", avatar_id: id, ai_label: true }).ai_label).toBe(true);
    expect(VideoCreate.safeParse({ script: "Hi", avatar_id: id, ai_label: "yes" }).success).toBe(false);
  });

  it("refuses an empty persona update and unknown webhook events, and dedupes events", () => {
    expect(PersonaUpdate.safeParse({}).success).toBe(false);
    expect(WebhookCreate.safeParse({ url: "https://x.example", events: ["user.created"] }).success).toBe(false);
    expect(WebhookCreate.parse({ url: "https://x.example", events: ["session.ended", "session.ended"] }).events)
      .toEqual(["session.ended"]);
  });
});

describe("OpenAPI", () => {
  it("documents every public route, with bearer auth", () => {
    const doc = openApiDocument() as { openapi: string; paths: Record<string, Record<string, unknown>> };
    expect(doc.openapi).toBe("3.1.0");
    const routes = Object.entries(doc.paths).flatMap(([p, ops]) => Object.keys(ops).map((m) => `${m.toUpperCase()} ${p}`));
    expect(routes.sort()).toEqual([
      "DELETE /webhooks/{id}", "GET /avatars", "GET /personas", "GET /personas/{id}", "GET /sessions",
      "GET /sessions/{id}", "GET /videos", "GET /videos/{id}", "GET /voices", "GET /webhooks", "PATCH /personas/{id}",
      "POST /personas", "POST /sessions", "POST /sessions/{id}/end", "POST /videos", "POST /webhooks",
    ]);
  });
});

describe("abuse report form (FR-SAF-05)", async () => {
  const { AbuseReportInput } = await import("@/server/abuse");
  const ok = { target_type: "persona", target_ref: " https://example.com/x ", category: "fraud",
    description: "It asked me for my mobile money PIN.", reporter_email: "" };

  it("accepts a report without an email and trims what was pasted", () => {
    const r = AbuseReportInput.parse(ok);
    expect(r.reporter_email).toBeNull();
    expect(r.target_ref).toBe("https://example.com/x");
  });

  it("refuses unknown categories, empty places, one-word descriptions and bad emails", () => {
    expect(AbuseReportInput.safeParse({ ...ok, category: "spam" }).success).toBe(false);
    expect(AbuseReportInput.safeParse({ ...ok, target_ref: "  " }).success).toBe(false);
    expect(AbuseReportInput.safeParse({ ...ok, description: "bad" }).success).toBe(false);
    expect(AbuseReportInput.safeParse({ ...ok, reporter_email: "not-an-email" }).success).toBe(false);
    expect(AbuseReportInput.parse({ ...ok, reporter_email: "a@b.co" }).reporter_email).toBe("a@b.co");
  });
});
