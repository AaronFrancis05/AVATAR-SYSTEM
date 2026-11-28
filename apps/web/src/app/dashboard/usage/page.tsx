import { redirect } from "next/navigation";
import { membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import s from "../../_app/app.module.css";

// This month's usage against the free allowance (FR-BIL-01 metering, FR-BIL-02 in test mode: warn
// at 20% left, stop at zero). Read through the member's own session: row-level security and
// org_allowance's member check decide what they see.
export const metadata = { title: "Usage" };
export const dynamic = "force-dynamic";

type Allowance = {
  plan: string; month_start: string; warn: boolean;
  live_used_s: number; live_allowed_s: number | null; live_left_s: number | null;
  video_used_s: number; video_allowed_s: number | null; video_left_s: number | null;
};

const minutes = (sec: number) => (sec / 60).toLocaleString("en-GB", { maximumFractionDigits: 1 });
const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Africa/Kampala" });

function Meter({ label, used, allowed }: { label: string; used: number; allowed: number | null }) {
  const share = allowed ? Math.min(1, used / allowed) : 0;
  return (
    <div className={s.card} style={{ padding: "1.25rem", display: "grid", gap: "0.5rem" }}>
      <h2 style={{ margin: 0, fontSize: "1.125rem" }}>{label}</h2>
      <p style={{ margin: 0, fontSize: "1.5rem", fontWeight: 700 }}>
        {minutes(used)} min{allowed !== null && <span className={s.muted} style={{ fontSize: "1rem", fontWeight: 400 }}> of {minutes(allowed)}</span>}
      </p>
      {allowed !== null && (
        <div role="meter" aria-label={`${label} used`} aria-valuemin={0} aria-valuemax={allowed} aria-valuenow={Math.round(used)}
          style={{ height: 8, borderRadius: 4, background: "var(--line)", overflow: "hidden" }}>
          <div style={{ width: `${share * 100}%`, height: "100%", background: share >= 0.8 ? "var(--live)" : "var(--primary)" }} />
        </div>
      )}
      <p className={s.muted} style={{ margin: 0, fontSize: "0.875rem" }}>
        {allowed === null ? "No monthly limit" : `${minutes(Math.max(0, allowed - used))} min left this month`}
      </p>
    </div>
  );
}

export default async function UsagePage() {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  if (!m) redirect("/welcome");
  const [{ data: a }, { data: sessions }, { data: videos }] = await Promise.all([
    user.rpc("org_allowance", { org: m.orgId }),
    user.from("sessions").select("id, created_at, active_seconds, end_reason, personas(name)").eq("org_id", m.orgId)
      .in("state", ["ended", "failed"]).gt("active_seconds", 0).order("created_at", { ascending: false }).limit(10),
    user.from("video_jobs").select("id, created_at, duration_s, status").eq("org_id", m.orgId)
      .order("created_at", { ascending: false }).limit(10),
  ]);
  const allowance = a as Allowance | null;
  if (!allowance) redirect("/dashboard");
  const resets = new Date(allowance.month_start);
  resets.setMonth(resets.getMonth() + 1);

  return (
    <div className={s.page}>
      <h1 className={s.head} style={{ fontSize: "2.25rem", margin: "1rem 0 0.5rem" }}>Usage</h1>
      <p className="lede">{m.orgName}, {allowance.plan} plan. This month so far; it resets on {when(resets.toISOString())} EAT.</p>
      {allowance.warn && (
        <p className="notice" role="status">
          Less than a fifth of this month&apos;s free minutes is left. New calls and videos stop when it runs out, and a call
          in progress ends when its time is up.
        </p>
      )}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(15rem, 1fr))", gap: "1rem", margin: "1rem 0 2rem" }}>
        <Meter label="Live calls" used={allowance.live_used_s} allowed={allowance.live_allowed_s} />
        <Meter label="Videos" used={allowance.video_used_s} allowed={allowance.video_allowed_s} />
      </div>

      <section aria-labelledby="recent-calls">
        <h2 id="recent-calls">Recent calls</h2>
        {(sessions ?? []).length === 0 ? <p>No calls yet.</p> : (
          <table>
            <thead><tr><th>When</th><th>Avatar</th><th>Length</th><th>Ended by</th></tr></thead>
            <tbody>
              {(sessions ?? []).map((r) => (
                <tr key={r.id as string}>
                  <td data-label="When">{when(r.created_at as string)}</td>
                  <td data-label="Avatar">{(r.personas as unknown as { name: string } | null)?.name ?? ""}</td>
                  <td data-label="Length">{minutes(Number(r.active_seconds))} min</td>
                  <td data-label="Ended by">{String(r.end_reason ?? "").replaceAll("_", " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section aria-labelledby="recent-videos">
        <h2 id="recent-videos">Recent videos</h2>
        {(videos ?? []).length === 0 ? <p>No videos yet.</p> : (
          <table>
            <thead><tr><th>When</th><th>Status</th><th>Length</th></tr></thead>
            <tbody>
              {(videos ?? []).map((r) => (
                <tr key={r.id as string}>
                  <td data-label="When">{when(r.created_at as string)}</td>
                  <td data-label="Status">{String(r.status)}</td>
                  <td data-label="Length">{r.duration_s ? `${Number(r.duration_s).toFixed(1)} s` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
