import { PGlite, type Transaction } from "@electric-sql/pglite";
import { pgcrypto } from "@electric-sql/pglite/contrib/pgcrypto";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { beforeEach, describe, expect, it } from "vitest";

// The migrations in supabase/migrations, applied in order on top of supabase-stub.sql, then
// exercised as different users (row-level security) and as the service role (servers).
const MIGRATIONS = fileURLToPath(new URL("../../../supabase/migrations/", import.meta.url));
const STUB = readFileSync(fileURLToPath(new URL("./supabase-stub.sql", import.meta.url)), "utf8");

const ID = {
  platform: "00000000-0000-0000-0000-000000000001",
  orgA: "00000000-0000-0000-0000-00000000000a",
  orgB: "00000000-0000-0000-0000-00000000000b",
  alice: "10000000-0000-0000-0000-000000000001", // owner, org A
  bob: "10000000-0000-0000-0000-000000000002", // developer, org A
  vic: "10000000-0000-0000-0000-000000000003", // viewer, org A
  carol: "10000000-0000-0000-0000-000000000004", // owner, org B
  deaf1: "10000000-0000-0000-0000-000000000005",
  deaf2: "10000000-0000-0000-0000-000000000006",
  hearing: "10000000-0000-0000-0000-000000000007",
  stockSubject: "20000000-0000-0000-0000-000000000001",
  amaraSubject: "20000000-0000-0000-0000-000000000002",
  stockConsent: "30000000-0000-0000-0000-000000000001",
  amaraConsent: "30000000-0000-0000-0000-000000000002",
  stockAvatar: "40000000-0000-0000-0000-000000000001",
  stockVoice: "50000000-0000-0000-0000-000000000001",
  twinAvatar: "40000000-0000-0000-0000-000000000002",
  twinVoice: "50000000-0000-0000-0000-000000000002",
  persona: "60000000-0000-0000-0000-000000000001",
};

type Who = keyof typeof ID | "service" | "anon";
let db: PGlite;

async function as<T>(who: Who, fn: (tx: Transaction) => Promise<T>): Promise<T> {
  return db.transaction(async (tx) => {
    if (who === "service") await tx.exec("set local role service_role");
    else if (who === "anon") await tx.exec("set local role anon");
    else {
      await tx.exec("set local role authenticated");
      await tx.query("select set_config('request.jwt.claims', $1, true)", [JSON.stringify({ sub: ID[who] })]);
    }
    return fn(tx);
  });
}

const rows = async (who: Who, sql: string, params: unknown[] = []) =>
  as(who, async (tx) => (await tx.query<Record<string, unknown>>(sql, params)).rows);

beforeEach(async () => {
  db = new PGlite({ extensions: { pgcrypto } });
  await db.exec(STUB);
  for (const file of readdirSync(MIGRATIONS).filter((f) => f.endsWith(".sql")).sort()) {
    await db.exec(readFileSync(MIGRATIONS + file, "utf8"));
  }
  // Seed as the database owner, as the consent service and API would through the service role.
  await db.exec(`
    insert into auth.users (id) values ('${ID.alice}'), ('${ID.bob}'), ('${ID.vic}'), ('${ID.carol}'),
      ('${ID.deaf1}'), ('${ID.deaf2}'), ('${ID.hearing}');
    insert into organisations (id, name, is_platform) values ('${ID.platform}', 'Platform', true),
      ('${ID.orgA}', 'School A', false), ('${ID.orgB}', 'Clinic B', false);
    insert into members (org_id, user_id, role) values ('${ID.orgA}', '${ID.alice}', 'owner'),
      ('${ID.orgA}', '${ID.bob}', 'developer'), ('${ID.orgA}', '${ID.vic}', 'viewer'),
      ('${ID.orgB}', '${ID.carol}', 'owner');
    insert into avatar_subjects (id, name) values ('${ID.stockSubject}', 'Stock model'),
      ('${ID.amaraSubject}', 'Twin subject');
    insert into consent_records (id, org_id, subject_id, purpose, scope, status, verified_at) values
      ('${ID.stockConsent}', '${ID.platform}', '${ID.stockSubject}', 'stock library', '{avatar,voice,video,live}', 'verified', now()),
      ('${ID.amaraConsent}', '${ID.orgA}', '${ID.amaraSubject}', 'school tutor', '{avatar,voice,live}', 'verified', now());
    insert into avatars (id, org_id, name, type, subject_id, consent_id, status) values
      ('${ID.stockAvatar}', '${ID.platform}', 'Amara', 'stock', '${ID.stockSubject}', '${ID.stockConsent}', 'ready'),
      ('${ID.twinAvatar}', '${ID.orgA}', 'Twin', 'video_twin', '${ID.amaraSubject}', '${ID.amaraConsent}', 'ready');
    insert into voices (id, org_id, name, language, type, provider, provider_voice, consent_id, status) values
      ('${ID.stockVoice}', '${ID.platform}', 'Rehema', 'sw', 'stock', 'sunbird', 'Rehema', '${ID.stockConsent}', 'ready'),
      ('${ID.twinVoice}', '${ID.orgA}', 'Twin voice', 'en', 'cloned', 'cartesia', 'v1', '${ID.amaraConsent}', 'ready');
    insert into personas (id, org_id, name, avatar_id, voice_id) values
      ('${ID.persona}', '${ID.orgA}', 'Tutor', '${ID.twinAvatar}', '${ID.twinVoice}');
    insert into sign_reviewers (user_id, deaf) values ('${ID.deaf1}', true), ('${ID.deaf2}', true), ('${ID.hearing}', false);
  `);
});

describe("organisation isolation (row-level security)", () => {
  it("shows each user only their own organisation's personas", async () => {
    expect(await rows("alice", "select id from personas")).toHaveLength(1);
    expect(await rows("carol", "select id from personas")).toHaveLength(0);
  });

  it("shows stock avatars and voices to every signed-in user, and nothing to anonymous callers", async () => {
    expect((await rows("carol", "select name from avatars")).map((r) => r.name)).toEqual(["Amara"]);
    expect((await rows("carol", "select name from voices")).map((r) => r.name)).toEqual(["Rehema"]);
    await expect(rows("anon", "select id from avatars")).rejects.toThrow(/permission denied/);
  });

  it("lets a viewer read but not write", async () => {
    expect(await rows("vic", "select id from personas")).toHaveLength(1);
    await expect(rows("vic", `update personas set name = 'x' returning id`)).resolves.toHaveLength(0);
    await expect(
      rows("vic", `insert into personas (org_id, name, avatar_id, voice_id) values ($1, 'x', $2, $3)`,
        [ID.orgA, ID.stockAvatar, ID.stockVoice]),
    ).rejects.toThrow(/row-level security/);
  });

  it("stops a user writing into another organisation", async () => {
    await expect(
      rows("carol", `insert into personas (org_id, name, avatar_id, voice_id) values ($1, 'x', $2, $3)`,
        [ID.orgA, ID.stockAvatar, ID.stockVoice]),
    ).rejects.toThrow(/row-level security/);
  });

  it("keeps API key hashes from developers and keys from being made outside the API", async () => {
    await db.query(`insert into api_keys (org_id, mode, prefix, key_hash) values ($1, 'test', 'av_test_ab', $2)`,
      [ID.orgA, "a".repeat(64)]);
    expect(await rows("alice", "select id from api_keys")).toHaveLength(1);
    expect(await rows("bob", "select id from api_keys")).toHaveLength(0);
    await expect(rows("alice", `insert into api_keys (org_id, mode, prefix, key_hash) values ($1, 'live', 'av_live_cd', $2)`,
      [ID.orgA, "b".repeat(64)])).rejects.toThrow(/row-level security/);
  });

  it("resolves an API key and counts its requests per window, for servers only (rate limits)", async () => {
    await db.query(`insert into api_keys (id, org_id, mode, prefix, key_hash) values
      ('70000000-0000-0000-0000-000000000001', $1, 'test', 'av_test_ab', $2),
      ('70000000-0000-0000-0000-000000000002', $1, 'live', 'av_live_cd', $3)`, [ID.orgA, "a".repeat(64), "b".repeat(64)]);
    await db.query(`update api_keys set revoked_at = now() where key_hash = $1`, ["b".repeat(64)]);
    const auth = (hash: string) => rows("service", `select * from api_authenticate($1, 3, 60)`, [hash]);
    const first = await auth("a".repeat(64));
    expect(first).toEqual([expect.objectContaining({ org_id: ID.orgA, mode: "test", hits: 1, limit_per_window: 3 })]);
    expect(new Date(first[0].reset_at as string).getTime()).toBeGreaterThan(Date.now());
    await auth("a".repeat(64));
    expect((await auth("a".repeat(64)))[0].hits).toBe(3);
    expect((await auth("a".repeat(64)))[0].hits).toBe(4); // the caller refuses above the limit
    expect(await auth("b".repeat(64))).toEqual([]); // revoked
    expect(await auth("c".repeat(64))).toEqual([]); // unknown
    expect((await rows("service", `select last_used_at from api_keys where key_hash = $1`, ["a".repeat(64)]))[0].last_used_at)
      .not.toBeNull();
    await expect(rows("alice", `select * from api_authenticate($1)`, ["a".repeat(64)])).rejects.toThrow(/permission denied/);
    await expect(rows("alice", `select * from api_rate_counters`)).rejects.toThrow(/permission denied/);
  });

  it("counts sign-in attempts per hashed bucket, for servers only (auth rate limits)", async () => {
    const hit = (bucket: string) => rows("service", `select public.auth_rate_hit($1, 900) as n`, [bucket]);
    expect((await hit("d".repeat(64)))[0].n).toBe(1);
    expect((await hit("d".repeat(64)))[0].n).toBe(2);
    expect((await hit("e".repeat(64)))[0].n).toBe(1);
    // Raw IPs or emails are refused, so only the app's HMAC can be stored.
    await expect(hit("203.0.113.9")).rejects.toThrow(/invalid rate bucket/);
    await expect(rows("alice", `select public.auth_rate_hit($1)`, ["d".repeat(64)])).rejects.toThrow(/permission denied/);
    await expect(rows("anon", `select public.auth_rate_hit($1)`, ["d".repeat(64)])).rejects.toThrow(/permission denied/);
    await expect(rows("alice", `select * from auth_rate_counters`)).rejects.toThrow(/permission denied/);
  });

  it("lets admins rename and revoke keys and edit their organisation, but nothing that bills, routes or un-revokes", async () => {
    await db.query(`insert into api_keys (id, org_id, mode, prefix, key_hash) values
      ('70000000-0000-0000-0000-000000000003', $1, 'test', 'av_test_ef', $2)`, [ID.orgA, "e".repeat(64)]);
    const key = "70000000-0000-0000-0000-000000000003";
    await rows("alice", `update api_keys set name = 'ci' where id = $1`, [key]);
    await expect(rows("alice", `update api_keys set key_hash = $2 where id = $1`, [key, "f".repeat(64)]))
      .rejects.toThrow(/permission denied/);
    await expect(rows("alice", `update api_keys set mode = 'live' where id = $1`, [key])).rejects.toThrow(/permission denied/);
    await rows("alice", `update api_keys set revoked_at = now() where id = $1`, [key]);
    await expect(rows("alice", `update api_keys set revoked_at = null where id = $1`, [key])).rejects.toThrow(/final/);
    await expect(rows("service", `update api_keys set revoked_at = null where id = $1`, [key])).rejects.toThrow(/final/);

    await rows("alice", `update organisations set name = 'School A2', billing_email = 'a@example.org' where id = $1`, [ID.orgA]);
    for (const col of ["plan = 'enterprise'", "is_platform = true", "data_region = 'us'"]) {
      await expect(rows("alice", `update organisations set ${col} where id = $1`, [ID.orgA]), col)
        .rejects.toThrow(/permission denied/);
    }
  });

  it("never returns webhook signing secrets to dashboard users", async () => {
    await db.query(`insert into webhook_endpoints (org_id, url, events) values ($1, 'https://example.org/h', '{session.ended}')`, [ID.orgA]);
    expect(await rows("alice", "select url from webhook_endpoints")).toHaveLength(1);
    await expect(rows("alice", "select secret from webhook_endpoints")).rejects.toThrow(/permission denied/);
    expect((await rows("service", "select secret from webhook_endpoints"))[0].secret).toMatch(/^[0-9a-f]{64}$/);
  });
});

describe("likeness needs consent", () => {
  const twin = (consent: string, org = ID.orgA) =>
    rows("service", `insert into avatars (org_id, name, type, consent_id, status) values ($1, 'New', 'video_twin', $2, 'ready')`, [org, consent]);

  it("accepts a verified consent of the same organisation", async () => {
    await expect(twin(ID.amaraConsent)).resolves.toBeDefined();
  });

  it("refuses pending, expired and out-of-scope consent, and another organisation's", async () => {
    await db.exec(`
      insert into consent_records (id, org_id, subject_id, purpose, scope, status) values
        ('30000000-0000-0000-0000-0000000000a1', '${ID.orgA}', '${ID.amaraSubject}', 'p', '{avatar}', 'pending');
      insert into consent_records (id, org_id, subject_id, purpose, scope, status, verified_at, expires_at) values
        ('30000000-0000-0000-0000-0000000000a2', '${ID.orgA}', '${ID.amaraSubject}', 'p', '{avatar}', 'verified', now(), now() - interval '1 day'),
        ('30000000-0000-0000-0000-0000000000a3', '${ID.orgA}', '${ID.amaraSubject}', 'p', '{voice}', 'verified', now(), null);
    `);
    await expect(twin("30000000-0000-0000-0000-0000000000a1")).rejects.toThrow(/not verified/);
    await expect(twin("30000000-0000-0000-0000-0000000000a2")).rejects.toThrow(/expired/);
    await expect(twin("30000000-0000-0000-0000-0000000000a3")).rejects.toThrow(/does not cover avatar/);
    await expect(twin(ID.amaraConsent, ID.orgB)).rejects.toThrow(/another organisation/);
  });

  it("lets a persona use stock assets but not another organisation's twin", async () => {
    await expect(rows("carol", `insert into personas (org_id, name, avatar_id, voice_id) values ($1, 'B tutor', $2, $3) returning id`,
      [ID.orgB, ID.stockAvatar, ID.stockVoice])).resolves.toHaveLength(1);
    await expect(rows("carol", `insert into personas (org_id, name, avatar_id, voice_id) values ($1, 'Copy', $2, $3)`,
      [ID.orgB, ID.twinAvatar, ID.stockVoice])).rejects.toThrow(/not available to this organisation/);
  });
});

describe("revoking consent", () => {
  beforeEach(async () => {
    await db.exec(`
      insert into webhook_endpoints (org_id, url, events) values ('${ID.orgA}', 'https://example.org/h', '{consent.revoked,session.ended}');
      insert into sessions (id, org_id, persona_id, mode, state) values
        ('70000000-0000-0000-0000-000000000001', '${ID.orgA}', '${ID.persona}', '3d', 'active');
      insert into video_jobs (org_id, persona_id, script, status) values ('${ID.orgA}', '${ID.persona}', 'Hello', 'queued');
    `);
    await rows("alice", `update consent_records set status = 'revoked', revoked_at = now() where id = $1`, [ID.amaraConsent]);
  });

  it("disables the avatar, voice and persona, ends the live session and cancels the video", async () => {
    const one = async (sql: string) => (await rows("service", sql))[0];
    expect(await one(`select status from avatars where id = '${ID.twinAvatar}'`)).toEqual({ status: "disabled" });
    expect(await one(`select status from voices where id = '${ID.twinVoice}'`)).toEqual({ status: "disabled" });
    expect(await one(`select status from personas where id = '${ID.persona}'`)).toEqual({ status: "disabled" });
    expect(await one(`select state, end_reason from sessions`)).toEqual({ state: "ending", end_reason: "consent_revoked" });
    expect(await one(`select status from video_jobs`)).toEqual({ status: "cancelled" });
  });

  it("queues the consent.revoked webhook and audits the cascade", async () => {
    expect((await rows("service", `select event from webhook_deliveries`)).map((r) => r.event)).toEqual(["consent.revoked"]);
    const audit = await rows("alice", `select action, details from audit_events where action = 'revoke_cascade'`);
    expect(audit[0].details).toMatchObject({ avatars: 1, voices: 1, personas: 1, sessions: 1, videos: 1 });
  });

  it("blocks new sessions on the persona and re-enabling the avatar", async () => {
    await expect(rows("service", `insert into sessions (org_id, persona_id, mode) values ($1, $2, '3d')`, [ID.orgA, ID.persona]))
      .rejects.toThrow(/not active/);
    await expect(rows("service", `update avatars set status = 'ready' where id = $1`, [ID.twinAvatar]))
      .rejects.toThrow(/not verified/);
  });

  it("does not let an admin un-revoke", async () => {
    await expect(rows("alice", `update consent_records set status = 'verified', revoked_at = null where id = $1`, [ID.amaraConsent]))
      .rejects.toThrow(/row-level security/);
  });
});

describe("audit log", () => {
  it("records consent changes and cannot be edited or deleted, even by the service role", async () => {
    const before = await rows("service", `select count(*)::int as n from audit_events`);
    expect(before[0].n).toBeGreaterThanOrEqual(2); // the two seeded consent records
    await expect(rows("service", `update audit_events set action = 'x'`)).rejects.toThrow(/append-only/);
    await expect(rows("service", `delete from audit_events`)).rejects.toThrow(/append-only/);
    await expect(rows("alice", `insert into audit_events (actor, action, object_type) values ('me', 'x', 'y')`))
      .rejects.toThrow(/permission denied/);
  });

  it("keeps an organisation's audit entries, detached, when the organisation is deleted", async () => {
    const org = "00000000-0000-0000-0000-0000000000cc";
    await db.query(`insert into organisations (id, name) values ($1, 'Leaving Ltd')`, [org]);
    await db.query(`select public.audit($1::uuid, 'user:x', 'organisation.created', 'organisation', $1::text)`, [org]);
    const id = (await rows("service", `select id from audit_events where object_id = $1`, [org]))[0].id;
    await rows("service", `delete from organisations where id = $1`, [org]);
    expect(await rows("service", `select org_id, action from audit_events where id = $1`, [id]))
      .toEqual([{ org_id: null, action: "organisation.created" }]);
    // Clearing org_id is the only change allowed, and only together with nothing else.
    await expect(rows("service", `update audit_events set action = 'x' where id = $1`, [id])).rejects.toThrow(/append-only/);
    const other = (await rows("service", `select id from audit_events where org_id is not null limit 1`))[0].id;
    await expect(rows("service", `update audit_events set org_id = null, action = 'x' where id = $1`, [other]))
      .rejects.toThrow(/append-only/);
  });

  it("does not let signed-in users forge audit entries or webhooks through the API", async () => {
    // Supabase grants EXECUTE on new functions straight to `authenticated`, and every function
    // in public is reachable at /rest/v1/rpc/<name>.
    await expect(rows("alice", `select public.audit($1, 'me', 'forged', 'x', null)`, [ID.orgA]))
      .rejects.toThrow(/permission denied/);
    await expect(rows("alice", `select public.queue_webhook($1, 'consent.revoked', '{}')`, [ID.orgA]))
      .rejects.toThrow(/permission denied/);
    const callable = await rows("service", `
      select p.proname from pg_proc p join pg_namespace n on n.oid = p.pronamespace
      where n.nspname = 'public' and has_function_privilege('authenticated', p.oid, 'execute')
      order by 1`);
    expect(callable.map((r) => r.proname)).toEqual(["admin_roles", "is_member", "is_platform_org", "org_allowance", "writer_roles"]);
  });
});

describe("session webhook", () => {
  it("queues session.ended once when a session ends", async () => {
    await db.exec(`insert into webhook_endpoints (org_id, url, events) values ('${ID.orgA}', 'https://example.org/h', '{session.ended}')`);
    const [{ id }] = await rows("service", `insert into sessions (org_id, persona_id, mode, state) values ($1, $2, '3d', 'active') returning id`,
      [ID.orgA, ID.persona]);
    await rows("service", `update sessions set state = 'ended', end_reason = 'user_left' where id = $1`, [id]);
    await rows("service", `update sessions set end_reason = 'again' where id = $1`, [id]);
    const sent = await rows("service", `select event, payload from webhook_deliveries`);
    expect(sent).toHaveLength(1);
    expect(sent[0].payload).toMatchObject({ session_id: id, state: "ended", end_reason: "user_left" });
  });
});

describe("video webhook", () => {
  it("queues video.completed once when a job completes or fails", async () => {
    await db.exec(`insert into webhook_endpoints (org_id, url, events) values ('${ID.orgA}', 'https://example.org/h', '{video.completed}')`);
    const [{ id }] = await rows("service", `insert into video_jobs (org_id, persona_id, script) values ($1, $2, 'Hello') returning id`,
      [ID.orgA, ID.persona]);
    await rows("service", `update video_jobs set status = 'rendering' where id = $1`, [id]);
    expect(await rows("service", `select 1 from webhook_deliveries`)).toHaveLength(0);
    await rows("service", `update video_jobs set status = 'completed', output_ref = 'videos/x.mp4' where id = $1`, [id]);
    await rows("service", `update video_jobs set output_ref = 'videos/y.mp4' where id = $1`, [id]);
    const sent = await rows("service", `select event, payload from webhook_deliveries`);
    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatchObject({ event: "video.completed", payload: { video_id: id, status: "completed" } });
  });

  it("lets dashboard users read a job but not change its status or failure reason", async () => {
    const [{ id }] = await rows("service", `insert into video_jobs (org_id, persona_id, script) values ($1, $2, 'Hello') returning id`,
      [ID.orgA, ID.persona]);
    await rows("alice", `update video_jobs set status = 'completed', error = 'x'`).catch(() => []);
    expect(await rows("alice", `select status, error from video_jobs where id = $1`, [id]))
      .toEqual([{ status: "queued", error: null }]);
  });

  it("starts unscreened with no visible label, and members cannot forge a screening verdict (FR-SAF-01)", async () => {
    const [{ id }] = await rows("service", `insert into video_jobs (org_id, persona_id, script) values ($1, $2, 'Hello') returning id`,
      [ID.orgA, ID.persona]);
    await rows("alice", `update video_jobs set screening = '{"allowed": true}', ai_label = true`).catch(() => []);
    expect(await rows("alice", `select ai_label, screening from video_jobs where id = $1`, [id]))
      .toEqual([{ ai_label: false, screening: null }]);
  });
});

describe("sign clip release", () => {
  const clip = "80000000-0000-0000-0000-000000000001";
  beforeEach(async () => {
    await db.exec(`insert into sign_clips (id, org_id, text, language, review_status) values ('${clip}', '${ID.orgA}', 'hello', 'ugsl', 'in_review')`);
  });
  const review = (who: "deaf1" | "deaf2" | "hearing", score: number) =>
    rows(who, `insert into sign_reviews (clip_id, reviewer_id, score, approved) values ($1, $2, $3, true)`, [clip, ID[who], score]);
  const release = () => rows("service", `update sign_clips set review_status = 'released' where id = $1`, [clip]);

  it("needs two Deaf approvals scoring 4 or more", async () => {
    await review("deaf1", 5);
    await review("hearing", 5);
    await expect(release()).rejects.toThrow(/has 1/);
    await review("deaf2", 3);
    await expect(release()).rejects.toThrow(/has 1/);
    await rows("deaf2", `update sign_reviews set score = 4 where clip_id = $1 and reviewer_id = $2`, [clip, ID.deaf2]);
    await expect(release()).resolves.toBeDefined();
  });

  it("does not let one reviewer approve as another", async () => {
    await expect(rows("deaf1", `insert into sign_reviews (clip_id, reviewer_id, score, approved) values ($1, $2, 5, true)`, [clip, ID.deaf2]))
      .rejects.toThrow(/row-level security/);
  });
});

describe("abuse reports (FR-SAF-05)", () => {
  const report = (ref: string, type = "persona") => rows("service",
    `insert into abuse_reports (target_type, target_ref, category, description) values ($1, $2, 'fraud', 'It asks callers for their PIN.')
     returning id, org_id, persona_id, video_job_id, session_id, status, due_at > now() + interval '47 hours' as due_in_48h`, [type, ref]);

  it("links a pasted link to the persona, video or session it names, and keeps reports from everyone but the service", async () => {
    const [byLink] = await report(`https://avatars.remwa.tech/talk?persona=${ID.persona}`);
    expect(byLink).toMatchObject({ persona_id: ID.persona, org_id: ID.orgA, status: "new", due_in_48h: true });
    const [{ id: video }] = await rows("service", `insert into video_jobs (org_id, persona_id, script) values ($1, $2, 'Hi') returning id`,
      [ID.orgA, ID.persona]);
    expect((await report(String(video), "video"))[0]).toMatchObject({ video_job_id: video, persona_id: ID.persona });
    expect((await report("no id here", "other"))[0]).toMatchObject({ persona_id: null, org_id: null });
    await expect(rows("anon", "select id from abuse_reports")).rejects.toThrow(/permission denied/);
    await expect(rows("alice", "select id from abuse_reports")).rejects.toThrow(/permission denied/);
    await expect(rows("anon", `insert into abuse_reports (target_type, target_ref, category, description)
      values ('other', 'x', 'other', 'long enough text')`)).rejects.toThrow(/permission denied/);
    const audit = await rows("service", `select actor, details from audit_events where action = 'abuse.reported'`);
    expect(audit).toHaveLength(3);
    expect(audit[0]).toMatchObject({ actor: "public", details: { category: "fraud" } });
  });

  it("takes the persona down: disabled, live sessions ended, videos withdrawn, rooms and files returned", async () => {
    const [{ id: session }] = await rows("service", `insert into sessions (org_id, persona_id, mode, state, room, started_at)
      values ($1, $2, '3d', 'active', 'session-x', now() - interval '30 seconds') returning id`, [ID.orgA, ID.persona]);
    await rows("service", `insert into video_jobs (org_id, persona_id, script, status, output_ref) values
      ($1, $2, 'a', 'completed', 'videos/org/a.mp4'), ($1, $2, 'b', 'queued', null)`, [ID.orgA, ID.persona]);
    const [{ id }] = await report(String(session), "session");
    const [{ result }] = await rows("service", `select abuse_takedown($1, $2, 'scam persona') as result`, [id, ID.alice]);
    expect(result).toMatchObject({ rooms: ["session-x"], files: ["videos/org/a.mp4"], persona_disabled: true,
      sessions_ended: 1, videos_withdrawn: 2 });
    expect(await rows("service", `select status from personas where id = $1`, [ID.persona])).toEqual([{ status: "disabled" }]);
    expect((await rows("service", `select state, end_reason from sessions where id = $1`, [session]))[0])
      .toEqual({ state: "ended", end_reason: "abuse_takedown" });
    expect(await rows("service", `select distinct status from video_jobs`)).toEqual([{ status: "cancelled" }]);
    expect((await rows("service", `select status, resolution from abuse_reports where id = $1`, [id]))[0])
      .toEqual({ status: "actioned", resolution: "scam persona" });
    expect(await rows("service", `select 1 from audit_events where action = 'abuse.takedown'`)).toHaveLength(1);
    // Again: nothing left to do, and no error.
    const [{ again }] = await rows("service", `select abuse_takedown($1, $2, 'x') as again`, [id, ID.alice]);
    expect(again).toMatchObject({ persona_disabled: false, sessions_ended: 0, videos_withdrawn: 0 });
    await expect(rows("alice", `select abuse_takedown($1, $2, 'x')`, [id, ID.alice])).rejects.toThrow(/permission denied/);
  });

  it("dismisses only with a reason, refuses takedown when nothing matched, and reminds once near the deadline", async () => {
    const [{ id }] = await report("a site we do not host", "other");
    await expect(rows("service", `select abuse_takedown($1, $2, 'x')`, [id, ID.alice])).rejects.toThrow(/nothing on the platform/);
    await expect(rows("service", `select abuse_dismiss($1, $2, '')`, [id, ID.alice])).rejects.toThrow(/say why/);
    await rows("service", `select abuse_dismiss($1, $2, 'Not on our platform')`, [id, ID.alice]);
    expect((await rows("service", `select status from abuse_reports where id = $1`, [id]))[0]).toEqual({ status: "dismissed" });
    await expect(rows("service", `select abuse_dismiss($1, $2, 'again')`, [id, ID.alice])).rejects.toThrow(/no open report/);

    const [{ id: late }] = await report(ID.persona);
    await rows("service", `update abuse_reports set due_at = now() + interval '2 hours' where id = $1`, [late]);
    expect(await rows("service", `select abuse_deadline_sweep() as n`)).toEqual([{ n: 1 }]);
    expect(await rows("service", `select abuse_deadline_sweep() as n`)).toEqual([{ n: 0 }]);
  });
});

describe("revocation that finishes (FR-CNS-04, FR-AVT-07)", () => {
  const HASH = "a".repeat(64);

  it("revokes by code, ends calls, withdraws videos, returns what to close and delete, and certifies it", async () => {
    await rows("service", `update avatar_subjects set revocation_token_hash = $1 where id = $2`, [HASH, ID.amaraSubject]);
    const [{ id: session }] = await rows("service", `insert into sessions (org_id, persona_id, mode, state, room, started_at)
      values ($1, $2, '3d', 'active', 'session-r', now()) returning id`, [ID.orgA, ID.persona]);
    await rows("service", `insert into video_jobs (org_id, persona_id, script, status, output_ref)
      values ($1, $2, 'a', 'completed', 'videos/orgA/a.mp4')`, [ID.orgA, ID.persona]);
    await rows("service", `insert into training_media (org_id, avatar_id, files) values ($1, $2, '["training/orgA/raw.mp4"]')`,
      [ID.orgA, ID.twinAvatar]);

    expect(await rows("service", `select revoke_subject($1) as r`, ["b".repeat(64)])).toEqual([{ r: null }]);
    const [{ r }] = await rows("service", `select revoke_subject($1) as r`, [HASH]);
    expect(r).toEqual({ subject_id: ID.amaraSubject, consents: [ID.amaraConsent] });
    // The cascade has already disabled the likeness; the call is only marked ending.
    expect(await rows("service", `select status from avatars where id = $1`, [ID.twinAvatar])).toEqual([{ status: "disabled" }]);

    const [{ work }] = await rows("service", `select revocation_complete($1) as work`, [ID.amaraConsent]);
    expect(work).toEqual({ rooms: ["session-r"], files: expect.arrayContaining(["videos/orgA/a.mp4", "training/orgA/raw.mp4"]),
      provider_voices: [{ provider: "cartesia", voice: "v1" }] });
    expect((await rows("service", `select state, end_reason from sessions where id = $1`, [session]))[0])
      .toEqual({ state: "ended", end_reason: "consent_revoked" });
    // Run again (a retry after a crash): the same rooms and files come back.
    const [{ again }] = await rows("service", `select revocation_complete($1) as again`, [ID.amaraConsent]);
    expect(again.rooms).toEqual(["session-r"]);

    const [{ cert }] = await rows("service", `select revocation_confirm($1, 1, 3) as cert`, [ID.amaraConsent]);
    expect(cert).toMatchObject({ consent_id: ID.amaraConsent, avatars_disabled: 1, voices_disabled: 1, personas_disabled: 1,
      live_calls_ended: 1, files_deleted: 3, videos_withdrawn: 1 });
    expect(await rows("service", `select output_ref from video_jobs`)).toEqual([{ output_ref: null }]);
    expect(await rows("service", `select 1 from training_media`)).toHaveLength(0);
    expect(await rows("service", `select 1 from audit_events where action = 'revocation.completed'`)).toHaveLength(1);
    // Confirming twice keeps the first certificate and audits once.
    const [{ same }] = await rows("service", `select revocation_confirm($1, 9, 9) as same`, [ID.amaraConsent]);
    expect(same).toEqual(cert);
    expect(await rows("service", `select 1 from audit_events where action = 'revocation.completed'`)).toHaveLength(1);
    // A second revoke with the same code shows the same consent, already revoked.
    expect((await rows("service", `select revoke_subject($1) as r`, [HASH]))[0].r.consents).toEqual([ID.amaraConsent]);
  });

  it("is for the service only and refuses consents that are not revoked", async () => {
    await expect(rows("alice", `select revoke_subject($1)`, [HASH])).rejects.toThrow(/permission denied/);
    await expect(rows("anon", `select revocation_complete($1)`, [ID.amaraConsent])).rejects.toThrow(/permission denied/);
    await expect(rows("service", `select revocation_complete($1)`, [ID.amaraConsent])).rejects.toThrow(/not revoked/);
  });
});

describe("metering and monthly allowances (FR-BIL-01, FR-BIL-02)", () => {
  const allowance = async (who: Who = "service", org = ID.orgA) =>
    (await rows(who, `select org_allowance($1) as a`, [org]))[0].a as Record<string, unknown>;

  it("records live seconds once when a session ends and video seconds when a render completes", async () => {
    const [{ id: s }] = await rows("service", `insert into sessions (org_id, persona_id, mode, state) values ($1, $2, '3d', 'active') returning id`,
      [ID.orgA, ID.persona]);
    await rows("service", `update sessions set state = 'ended', ended_at = now(), active_seconds = 90 where id = $1`, [s]);
    await rows("service", `update sessions set end_reason = 'x' where id = $1`, [s]); // a later edit: no second charge
    const [{ id: v }] = await rows("service", `insert into video_jobs (org_id, persona_id, script) values ($1, $2, 'Hello there') returning id`,
      [ID.orgA, ID.persona]);
    await rows("service", `update video_jobs set status = 'rendering' where id = $1`, [v]);
    await rows("service", `update video_jobs set status = 'completed', duration_s = 4.5 where id = $1`, [v]);
    expect(await rows("service", `select kind, quantity::float as q from usage_events order by id`))
      .toEqual([{ kind: "live_seconds_3d", q: 90 }, { kind: "video_seconds", q: 4.5 }]);
    expect(await allowance()).toMatchObject({ plan: "free", live_used_s: 90, live_left_s: 3510, video_used_s: 4.5,
      video_left_s: 595.5, warn: false });
  });

  it("refuses new sessions and videos at zero with HTTP 402, warns under 20%, and never limits the platform", async () => {
    await rows("service", `insert into usage_events (org_id, kind, quantity) values ($1, 'live_seconds_3d', 3000), ($1, 'video_seconds', 590)`, [ID.orgA]);
    expect(await allowance()).toMatchObject({ live_left_s: 600, video_left_s: 10, warn: true });
    // 10 s of video left: a short script fits, a long one does not.
    await rows("service", `insert into video_jobs (org_id, persona_id, script) values ($1, $2, 'Short one.')`, [ID.orgA, ID.persona]);
    await expect(rows("service", `insert into video_jobs (org_id, persona_id, script) values ($1, $2, $3)`,
      [ID.orgA, ID.persona, "word ".repeat(100)])).rejects.toMatchObject({ code: "PT402" });
    await rows("service", `insert into usage_events (org_id, kind, quantity) values ($1, 'live_seconds_3d', 600)`, [ID.orgA]);
    await expect(rows("service", `insert into sessions (org_id, persona_id, mode) values ($1, $2, '3d')`, [ID.orgA, ID.persona]))
      .rejects.toThrow(/used its 60 free live minutes/);
    // Last month's usage does not count.
    await rows("service", `update usage_events set at = usage_month_start() - interval '1 day'`);
    await rows("service", `insert into sessions (org_id, persona_id, mode) values ($1, $2, '3d')`, [ID.orgA, ID.persona]);
    expect((await allowance("service", ID.platform)).live_left_s).toBeNull();
  });

  it("meters LiveKit plugin sessions (audio_to_video) as 3D live time and limits them the same (FR-DEV-02)", async () => {
    const [{ id: s }] = await rows("service", `insert into sessions (org_id, persona_id, mode, state, started_at)
      values ($1, $2, 'audio_to_video', 'active', now()) returning id`, [ID.orgA, ID.persona]);
    await rows("service", `update sessions set state = 'ended', ended_at = now(), active_seconds = 30 where id = $1`, [s]);
    expect(await rows("service", `select kind, quantity::float as q from usage_events where session_id = $1`, [s]))
      .toEqual([{ kind: "live_seconds_3d", q: 30 }]);
    await rows("service", `insert into usage_events (org_id, kind, quantity) values ($1, 'live_seconds_3d', 3600)`, [ID.orgA]);
    await expect(rows("service", `insert into sessions (org_id, persona_id, mode, state) values ($1, $2, 'audio_to_video', 'active')`,
      [ID.orgA, ID.persona])).rejects.toMatchObject({ code: "PT402" });
  });

  it("lets members read only their own organisation's allowance", async () => {
    expect((await allowance("alice")).plan).toBe("free");
    await expect(allowance("carol")).rejects.toThrow(/not a member/);
    await expect(allowance("anon")).rejects.toThrow(/permission denied/);
  });
});
