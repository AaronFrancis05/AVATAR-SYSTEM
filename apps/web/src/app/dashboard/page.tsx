import { redirect } from "next/navigation";
import { membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import { catalog, LANGUAGES, personas, portrait, recentSessions } from "@/server/workspace";
import s from "../_app/app.module.css";
import { Icon } from "../_landing/icons";
import { Tour } from "./tour";

export const metadata = { title: "Home" };
export const dynamic = "force-dynamic";

// Workspace home (Figma 111:37): "What should your avatar do?" prompt box. Describing the job
// opens the setup wizard with it prefilled as the persona's instructions (FR-PER-01).
const STARTERS = [
  ["Clinic front desk", "Answer patients' questions about opening hours, prices and how to book. Hand over to the front desk if someone is unwell."],
  ["Revision tutor", "Help learners revise this term's topics. Explain simply, ask short questions, and repeat in their language when asked."],
  ["Bank branch helper", "Explain account types, opening hours and the documents customers need. Never ask for PINs or passwords."],
  ["Product presenter", "Present our new product in under a minute: what it is, who it is for, and where to buy it."],
  ["Public notice", "Read out community notices clearly and answer follow-up questions about dates and places."],
] as const;

const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Africa/Kampala" });
const mins = (sec: number) => `${Math.floor(sec / 60)} min ${String(Math.round(sec % 60)).padStart(2, "0")} s`;

export default async function Home() {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  if (!m) redirect("/welcome");
  const [{ avatars }, mine, sessions] = await Promise.all([catalog(m.orgId), personas(user, m.orgId), recentSessions(user, m.orgId)]);
  const byId = new Map(avatars.map((a) => [a.id, a]));
  const ready = avatars.filter((a) => a.status === "ready");
  const first = ready[0];
  const personaName = new Map(mine.map((p) => [p.id, p.name]));

  return (
    <main className={s.page}>
      <div className={s.homeHead}>
        <h1 className={s.head}>What should your avatar do?</h1>
        <p>Describe the job in plain words. We set up the avatar, voice and instructions, and you check it before anyone sees it.</p>
      </div>

      <form action="/dashboard/setup" method="get" className={s.prompt} data-tour="prompt">
        <div className={s.segment} role="radiogroup" aria-label="Mode">
          <label><input type="radio" name="mode" value="live" defaultChecked /><Icon name="mic" size={16} />Live talk</label>
          <label><input type="radio" name="mode" value="video" /><Icon name="video" size={16} />Script to video</label>
        </div>
        <label htmlFor="job" className="sr-only">Describe the job</label>
        <textarea id="job" name="job" className={s.promptText} required maxLength={2000}
          placeholder="Answer patients' questions about our opening hours, prices and how to book, in Luganda and English." />
        <div className={s.controls}>
          <div className={s.pills}>
            {first && (
              <span className={s.chip}>
                {portrait(first) && <img src={portrait(first)!} alt="" width={24} height={24} />}
                {first.name}
                <input type="hidden" name="avatar" value={first.id} />
              </span>
            )}
            <select name="language" className={s.chip} aria-label="Main language" defaultValue="lg">
              {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
            </select>
          </div>
          <button type="submit" className={s.send} aria-label="Set up this avatar"><Icon name="up" size={20} /></button>
        </div>
      </form>

      <nav className={s.starters} aria-label="Starters" data-tour="starters">
        {STARTERS.map(([label, job]) => (
          <a key={label} className={`${s.chip} ${s.chipOutline}`} href={`/dashboard/setup?job=${encodeURIComponent(job)}`}>{label}</a>
        ))}
      </nav>

      <div className={s.lower}>
        <section aria-labelledby="mine">
          <div className={s.panelHead}><h2 id="mine" className={s.head}>Your avatars</h2><a href="/dashboard/avatars">Library</a></div>
          {mine.length === 0 ? (
            <div className={s.empty}>
              <p style={{ margin: 0 }}>No avatars set up yet. Describe a job above, or start from a starter.</p>
              <a className={`${s.btn} ${s.sm} ${s.primary}`} href="/dashboard/setup">Set up your first avatar</a>
            </div>
          ) : (
            <div className={s.avatarRow}>
              {mine.slice(0, 4).map((p) => {
                const a = byId.get(p.avatar_id);
                const src = a ? portrait(a) : null;
                return (
                  <a key={p.id} className={s.avatarCard} href={`/dashboard/setup?persona=${p.id}&step=4`} title={`Talk to ${p.name}`}>
                    <span className={`${s.avatarThumb} ${a?.spec === "AV-02" ? s.sage : s.sand}`}>
                      <span className={s.badge}>{p.status === "active" ? "Active" : "Off"}</span>
                      {src && <img src={src} alt="" width={320} height={370} />}
                    </span>
                    <strong>{p.name}</strong>
                    <span className={s.muted} style={{ fontSize: "0.8125rem" }}>{a?.name ?? "Avatar"} · {LANGUAGES.find((l) => l.code === p.language)?.name ?? p.language}</span>
                  </a>
                );
              })}
            </div>
          )}
        </section>

        <section aria-labelledby="recent" className={s.card}>
          <div className={s.panelHead}><h2 id="recent" className={s.head}>Recent sessions</h2></div>
          {sessions.length === 0 ? (
            <p className={s.muted} style={{ margin: 0 }}>
              No sessions yet. Sessions appear here once someone talks to one of your avatars, through the API or a shared link.
            </p>
          ) : (
            <table className={`${s.table} ${s.sessions}`}>
              <thead><tr><th>When</th><th>Avatar</th><th>Mode</th><th>Talk time</th><th>Status</th></tr></thead>
              <tbody>
                {sessions.map((r) => (
                  <tr key={r.id}>
                    <td className={s.cWhen}>{when(r.started_at ?? r.created_at)}</td>
                    <td className={s.cName}><strong>{personaName.get(r.persona_id) ?? "Avatar"}</strong></td>
                    <td className={s.cMode}>{r.mode === "audio_to_video" ? "Video" : "Live"}</td>
                    <td className={`${s.mono} ${s.cTime}`}>{mins(r.active_seconds)}</td>
                    <td className={s.cState}><span className={s.state} data-state={r.state}>{r.state.replaceAll("_", " ")}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
      <Tour />
    </main>
  );
}
