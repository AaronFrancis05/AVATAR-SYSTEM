import { afterAll, describe, expect, it } from "vitest";
import { db } from "@/server/db";

// The public pages' session check (FR-AUTH-01) against a running app (`pnpm dev`, or
// SESSION_TEST_URL) and the live Supabase project. A throwaway user signs in through
// /auth/callback with a generated magic link (no email is sent) and is deleted afterwards.

const LIVE = process.env.LIVE_API_TESTS === "1" || import.meta.env.MODE === "live";
const BASE = process.env.SESSION_TEST_URL ?? "http://localhost:3000";
const RUN = `apitest-session-${Date.now()}`;
const made: { users: string[]; orgs: string[] } = { users: [], orgs: [] };

/** Cookies from Set-Cookie headers, kept like a browser would (an empty value deletes). */
function absorb(jar: Map<string, string>, res: Response) {
  for (const line of res.headers.getSetCookie()) {
    const [pair] = line.split(";");
    const i = pair.indexOf("=");
    const name = pair.slice(0, i).trim();
    const value = pair.slice(i + 1).trim();
    if (!value || /max-age=0/i.test(line)) jar.delete(name); else jar.set(name, value);
  }
}
const header = (jar: Map<string, string>) => [...jar].map(([k, v]) => `${k}=${v}`).join("; ");

async function session(jar: Map<string, string>) {
  const res = await fetch(`${BASE}/auth/session`, { headers: { cookie: header(jar) } });
  absorb(jar, res);
  return { res, body: await res.json() };
}

/** Signs a user in from a fresh "browser" (cookie jar); makes the user first if needed. */
async function signIn(name = "a"): Promise<{ jar: Map<string, string>; id: string; email: string }> {
  const email = `${RUN}-${name}@example.org`;
  let id = (await db().auth.admin.listUsers({ perPage: 200 })).data.users.find((u) => u.email === email)?.id;
  if (!id) {
    const created = await db().auth.admin.createUser({ email, email_confirm: true });
    if (created.error) throw created.error;
    id = created.data.user.id;
    made.users.push(id);
  }
  const link = await db().auth.admin.generateLink({ type: "magiclink", email });
  if (link.error) throw link.error;
  const jar = new Map<string, string>();
  const res = await fetch(`${BASE}/auth/callback?token_hash=${link.data.properties.hashed_token}&type=magiclink&next=/`,
    { redirect: "manual" });
  absorb(jar, res);
  return { jar, id, email };
}

describe.skipIf(!LIVE)("session check for public pages (live)", () => {
  afterAll(async () => {
    for (const id of made.orgs) await db().from("organisations").delete().eq("id", id);
    for (const id of made.users) await db().auth.admin.deleteUser(id);
  });

  it("answers signed_out without a cookie, and is never cached", async () => {
    const { res, body } = await session(new Map());
    expect(body).toEqual({ state: "signed_out" });
    expect(res.headers.get("cache-control")).toMatch(/no-store/);
  });

  it("answers signed_out for a forged or garbled session cookie", async () => {
    const jar = new Map([["sb-forged-auth-token", "base64-eyJhY2Nlc3NfdG9rZW4iOiJub3BlIn0"]]);
    expect((await session(jar)).body).toEqual({ state: "signed_out" });
    const ref = new URL(process.env.SUPABASE_URL!).hostname.split(".")[0];
    expect((await session(new Map([[`sb-${ref}-auth-token`, "garbage"]]))).body).toEqual({ state: "signed_out" });
  });

  it("walks a new user from setup to dashboard, then back out on sign-out", async () => {
    const { jar, id, email } = await signIn();
    expect([...jar.keys()].some((k) => k.includes("auth-token"))).toBe(true);
    const setup = (await session(jar)).body;
    expect(setup).toMatchObject({ state: "setup", href: "/welcome", label: "Finish setup" });
    expect(setup.acct).toMatch(/^[0-9a-f]{32}$/);
    expect(JSON.stringify(setup)).not.toContain(id);

    const org = await db().from("organisations").insert({ name: `${RUN}-org`, billing_email: email }).select("id").single();
    if (org.error) throw org.error;
    made.orgs.push(org.data.id);
    const mem = await db().from("members").insert({ org_id: org.data.id, user_id: id, role: "viewer" });
    if (mem.error) throw mem.error;
    expect((await session(jar)).body).toEqual({ state: "signed_in", href: "/dashboard", label: "Dashboard", acct: setup.acct });

    // The landing page stays static and the same for everyone: nothing about the visitor in it.
    const home = await fetch(`${BASE}/`, { headers: { cookie: header(jar) } });
    expect(await home.text()).not.toContain(email);

    const stale = new Map(jar);
    const out = await fetch(`${BASE}/auth/signout`, {
      method: "POST", redirect: "manual", headers: { cookie: header(jar), origin: BASE, "sec-fetch-site": "same-origin" },
    });
    expect(out.status).toBe(303);
    absorb(jar, out);
    expect((await session(jar)).body).toEqual({ state: "signed_out" });
    // A copy of the old cookies (another tab, a stolen cookie) no longer counts once signed out.
    expect((await session(stale)).body.state).not.toBe("signed_in");
  });

  it("keeps two browsers in step: same tag, then both out after sign out everywhere", async () => {
    const laptop = await signIn("b");
    const phone = await signIn("b");
    const a = (await session(laptop.jar)).body;
    const b = (await session(phone.jar)).body;
    expect(a.state).toBe("setup");
    expect(b.acct).toBe(a.acct);

    const form = new FormData();
    form.set("scope", "global");
    const out = await fetch(`${BASE}/auth/signout`, {
      method: "POST", redirect: "manual", body: form,
      headers: { cookie: header(laptop.jar), origin: BASE, "sec-fetch-site": "same-origin" },
    });
    expect(out.status).toBe(303);
    absorb(laptop.jar, out);
    expect((await session(laptop.jar)).body).toEqual({ state: "signed_out" });
    // The other browser still holds its cookies, but its session is gone on the server.
    expect((await session(phone.jar)).body).toEqual({ state: "signed_out" });
  });

  it("gives a different account a different tag (account switch in another tab)", async () => {
    const one = await signIn("c");
    const two = await signIn("d");
    const t1 = (await session(one.jar)).body.acct;
    const t2 = (await session(two.jar)).body.acct;
    expect(t1).toMatch(/^[0-9a-f]{32}$/);
    expect(t2).toMatch(/^[0-9a-f]{32}$/);
    expect(t1).not.toBe(t2);
  });

  it("refuses a cross-site sign-out", async () => {
    const res = await fetch(`${BASE}/auth/signout`, {
      method: "POST", redirect: "manual", headers: { origin: "https://evil.example", "sec-fetch-site": "cross-site" },
    });
    expect(res.status).toBe(403);
  });
});
