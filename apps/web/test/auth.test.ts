import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import {
  accountTag, breachCount, Email, enabledProviders, hasSessionCookie, mfaRequiredFor, passwordProblem, rateBucket, safeNext,
  sessionView, TotpCode, unreachable,
} from "@/server/auth-policy";

describe("sign-in redirects (open redirect guard)", () => {
  it("keeps paths on this site", () => {
    expect(safeNext("/dashboard/keys?tab=live#new")).toBe("/dashboard/keys?tab=live#new");
    expect(safeNext("/welcome")).toBe("/welcome");
  });
  it("sends everything else to the dashboard", () => {
    for (const bad of ["https://evil.example", "//evil.example", "/\\evil.example", "\\\\evil.example", "javascript:alert(1)",
      "evil.example", "/x\nLocation: https://evil.example", "/x\\y", "/\tevil.example", "", null, undefined, 42, "/" + "a".repeat(600)]) {
      expect(safeNext(bad)).toBe("/dashboard");
    }
  });
});

describe("passwords (NIST SP 800-63B)", () => {
  it("asks for 12 to 72 bytes and no composition rules", () => {
    expect(passwordProblem("short pass")).toMatch(/at least 12/);
    expect(passwordProblem("correct horse battery")).toBeNull();
    expect(passwordProblem("alllowercaseletters")).toBeNull();
    expect(passwordProblem("é".repeat(37))).toMatch(/72 bytes/); // 74 bytes in UTF-8
    expect(passwordProblem(" ".repeat(14))).toMatch(/only spaces/);
    expect(passwordProblem("aaaaaaaaaaaaaa")).toMatch(/repeated/);
  });
  it("refuses a password containing the email's name", () => {
    expect(passwordProblem("aaron-likes-tea-2026", "aaron@example.com")).toMatch(/email/);
    expect(passwordProblem("tea at four o'clock", "aaron@example.com")).toBeNull();
  });
  it("checks breaches by a 5-character hash prefix only, and fails open", async () => {
    const pw = "password1234";
    const sha1 = createHash("sha1").update(pw).digest("hex").toUpperCase();
    let asked = "";
    const fake = (async (url: string) => {
      asked = url;
      return new Response(`0000000000000000000000000000000000A:0\r\n${sha1.slice(5)}:2413\r\n`);
    }) as unknown as typeof fetch;
    expect(await breachCount(pw, fake)).toBe(2413);
    expect(asked).toBe(`https://api.pwnedpasswords.com/range/${sha1.slice(0, 5)}`);
    expect(asked).not.toContain(sha1.slice(5));
    expect(await breachCount("not in the list at all", fake)).toBe(0);
    const down = (async () => { throw new Error("offline"); }) as unknown as typeof fetch;
    expect(await breachCount(pw, down)).toBeNull();
  });
});

describe("inputs", () => {
  it("normalises email and reads authenticator codes", () => {
    expect(Email.parse("  Aaron@Example.COM ")).toBe("aaron@example.com");
    expect(Email.safeParse("not-an-email").success).toBe(false);
    expect(TotpCode.parse("123 456")).toBe("123456");
    expect(TotpCode.safeParse("12345").success).toBe(false);
    expect(TotpCode.safeParse("12345a").success).toBe(false);
  });
});

describe("rate-limit buckets (privacy)", () => {
  it("never store the IP or email, and differ by key and by kind", () => {
    const b = rateBucket("secret-1", "signin-ip", "203.0.113.9");
    expect(b).toMatch(/^[0-9a-f]{64}$/);
    expect(b).not.toContain("203");
    expect(rateBucket("secret-1", "signin-ip", "203.0.113.9")).toBe(b);
    expect(rateBucket("secret-2", "signin-ip", "203.0.113.9")).not.toBe(b);
    expect(rateBucket("secret-1", "mail-ip", "203.0.113.9")).not.toBe(b);
    expect(rateBucket("secret-1", "signin-email", "A@B.CO")).toBe(rateBucket("secret-1", "signin-email", "a@b.co"));
  });
});

describe("providers and MFA rule", () => {
  it("shows only providers switched on, and only known ones", () => {
    expect(enabledProviders("")).toEqual([]);
    expect(enabledProviders("github, Google ,apple")).toEqual(["google", "github"]);
  });
  it("requires a second factor for owners and admins only", () => {
    expect(["owner", "admin", "developer", "creator", "viewer", null].map(mfaRequiredFor))
      .toEqual([true, true, false, false, false, false]);
  });
});

describe("public pages see who is signed in (FR-AUTH-01)", () => {
  it("sends each signed-in state to the page that finishes it", () => {
    const acct = "a".repeat(32);
    expect(sessionView({ user: true, acct, member: true })).toEqual({ state: "signed_in", href: "/dashboard", label: "Dashboard", acct });
    expect(sessionView({ user: true, acct, mfaPending: true, member: true })).toMatchObject({ state: "mfa", href: "/login/mfa", acct });
    expect(sessionView({ user: true, acct, member: false })).toMatchObject({ state: "setup", href: "/welcome", acct });
    expect(sessionView({ user: true })).toEqual({ state: "signed_out" });
    expect(sessionView({ user: false })).toEqual({ state: "signed_out" });
    expect(sessionView(null)).toEqual({ state: "unknown" });
  });
  it("tags accounts opaquely: stable per user, different across users and secrets", () => {
    const id = "6b1f0c1e-0000-4000-8000-000000000001";
    expect(accountTag("s1", id)).toBe(accountTag("s1", id));
    expect(accountTag("s1", id)).toMatch(/^[0-9a-f]{32}$/);
    expect(accountTag("s1", id)).not.toBe(accountTag("s1", id.replace(/1$/, "2")));
    expect(accountTag("s1", id)).not.toBe(accountTag("s2", id));
    expect(accountTag("s1", id)).not.toContain(id.slice(0, 8));
  });
  it("finds the Supabase session cookie, chunked or not, and nothing else", () => {
    expect(hasSessionCookie(["sb-abcd-auth-token"])).toBe(true);
    expect(hasSessionCookie(["consent", "sb-abcd-auth-token.0", "sb-abcd-auth-token.1"])).toBe(true);
    expect(hasSessionCookie(["sb-abcd-auth-token-code-verifier"])).toBe(false);
    expect(hasSessionCookie(["consent", "auth-token"])).toBe(false);
    expect(hasSessionCookie([])).toBe(false);
  });
  it("tells an outage apart from a signed-out visitor", () => {
    expect(unreachable({ name: "AuthRetryableFetchError", status: 0 })).toBe(true);
    expect(unreachable({ name: "AuthApiError", status: 503 })).toBe(true);
    expect(unreachable({ name: "AuthUnknownError" })).toBe(true);
    expect(unreachable({ name: "AuthApiError", status: 401 })).toBe(false);
    expect(unreachable({ name: "AuthApiError", status: 403 })).toBe(false);
    expect(unreachable({ name: "AuthSessionMissingError", status: 400 })).toBe(false);
    expect(unreachable(null)).toBe(false);
  });
});
