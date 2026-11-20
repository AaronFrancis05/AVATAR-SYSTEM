import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import {
  breachCount, Email, enabledProviders, mfaRequiredFor, passwordProblem, rateBucket, safeNext, TotpCode,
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
