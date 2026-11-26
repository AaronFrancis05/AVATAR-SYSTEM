import { notFound } from "next/navigation";
import { ABUSE_CATEGORIES, isPlatformAdmin, listReports, type ReportRow } from "@/server/abuse";
import { requireUser } from "@/server/session";
import s from "../../_app/app.module.css";
import { Decide } from "./decide";

// The abuse queue (FR-SAF-05): open reports, the oldest deadline first, for platform owners and
// admins. Everyone else gets a 404, so the page does not show that it exists.
export const metadata = { title: "Abuse reports" };
export const dynamic = "force-dynamic";

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Africa/Kampala" }) + " EAT";

function timeLeft(due: string): string {
  const hours = (new Date(due).getTime() - Date.now()) / 3_600_000;
  if (hours < 0) return `Overdue by ${Math.ceil(-hours)} h`;
  return hours < 1 ? "Due within the hour" : `${Math.floor(hours)} h left`;
}

function target(r: ReportRow): string {
  if (r.personas) return `Persona "${r.personas.name}" (${r.personas.status})`;
  if (r.video_job_id) return `Video ${r.video_job_id}`;
  return "Nothing on the platform matched";
}

export default async function ReportsPage() {
  const { who } = await requireUser();
  if (!(await isPlatformAdmin(who.id))) notFound();
  const [open, closed] = await Promise.all([listReports(true), listReports(false)]);

  return (
    <div className={s.page}>
      <h1 className={s.head} style={{ fontSize: "2.25rem", margin: "1rem 0 0.5rem" }}>Abuse reports</h1>
      <p className="lede">Each report must be actioned within 48 hours. Taking down disables the persona, ends its live
        calls and withdraws its videos. Every decision goes in the audit log.</p>

      <section aria-labelledby="open">
        <h2 id="open">Open ({open.length})</h2>
        {open.length === 0 ? <p>Nothing waiting.</p> : open.map((r) => (
          <article key={r.id} className={s.card} style={{ padding: "1.25rem", marginBottom: "1rem", display: "grid", gap: "0.75rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: "1rem", flexWrap: "wrap" }}>
              <strong>{ABUSE_CATEGORIES[r.category] ?? r.category}</strong>
              <span className={new Date(r.due_at).getTime() < Date.now() ? "error" : s.muted}>
                {timeLeft(r.due_at)} (due {when(r.due_at)})
              </span>
            </div>
            <dl className={s.facts}>
              <div><dt>Matched</dt><dd>{target(r)}</dd></div>
              <div><dt>Reporter said</dt><dd style={{ overflowWrap: "anywhere" }}>{r.target_type}: {r.target_ref}</dd></div>
              <div><dt>Received</dt><dd>{when(r.created_at)}</dd></div>
              <div><dt>Reply to</dt><dd>{r.reporter_email ?? "No email given"}</dd></div>
            </dl>
            <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{r.description}</p>
            <Decide id={r.id} canTakeDown={Boolean(r.persona_id || r.video_job_id)} />
          </article>
        ))}
      </section>

      <section aria-labelledby="closed">
        <h2 id="closed">Recently closed</h2>
        {closed.length === 0 ? <p>None yet.</p> : (
          <table>
            <thead><tr><th>Closed</th><th>Category</th><th>Target</th><th>Decision</th><th>Note</th></tr></thead>
            <tbody>
              {closed.map((r) => (
                <tr key={r.id}>
                  <td data-label="Closed">{r.handled_at ? when(r.handled_at) : ""}</td>
                  <td data-label="Category">{ABUSE_CATEGORIES[r.category] ?? r.category}</td>
                  <td data-label="Target">{target(r)}</td>
                  <td data-label="Decision">{r.status === "actioned" ? "Taken down" : "Dismissed"}</td>
                  <td data-label="Note">{r.resolution}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
