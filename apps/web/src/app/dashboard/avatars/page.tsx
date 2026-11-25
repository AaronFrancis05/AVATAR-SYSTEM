import { redirect } from "next/navigation";
import { membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import { catalog, LANGUAGES, personas, portrait } from "@/server/workspace";
import s from "../../_app/app.module.css";
import { Icon } from "../../_landing/icons";

export const metadata = { title: "Avatars" };
export const dynamic = "force-dynamic";

// Avatar library (Figma "v4 · Avatar library", node 112:43; FR-AVT-01). Lists the stock library
// and the organisation's own avatars, including ones still being prepared, with a detail panel.
export default async function AvatarsPage({ searchParams }: { searchParams: Promise<{ id?: string }> }) {
  const { id } = await searchParams;
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);
  if (!m) redirect("/welcome");
  const [{ avatars }, mine] = await Promise.all([catalog(m.orgId), personas(user, m.orgId)]);
  const picked = avatars.find((a) => a.id === id) ?? avatars.find((a) => a.status === "ready") ?? avatars[0];
  const tint = (spec: string | null) => (spec === "AV-02" ? s.sage : s.sand);
  const usedBy = picked ? mine.filter((p) => p.avatar_id === picked.id) : [];

  return (
    <div className={s.page}>
      <div className={s.libHead}>
        <div>
          <p className={s.overline}>Library</p>
          <h1 className={s.head}>Avatars</h1>
          <p className={s.muted} style={{ margin: "0.5rem 0 0" }}>Pick one to talk live or make videos. Each one speaks Luganda, Swahili and English.</p>
        </div>
        <a className={`${s.btn} ${s.primary}`} href="/dashboard/setup"><Icon name="plus" size={16} />New avatar</a>
      </div>

      <div className={s.libLayout}>
        <div className={s.grid4} style={{ paddingTop: "1rem" }}>
          {avatars.map((a) => {
            const src = portrait(a);
            return (
              <a key={a.id} className={s.libCard} href={`/dashboard/avatars?id=${a.id}#detail`} aria-current={a.id === picked?.id ? "true" : undefined}>
                <div className={s.libStage}>
                  <span className={`${s.libBg} ${tint(a.spec)}`} />
                  {src && <img className={s.libImg} src={src} alt="" width={320} height={370} />}
                  <span className={s.badge}>
                    {a.status === "ready" ? <><span className={s.liveDot} style={{ background: "var(--success)" }} />Ready</> : "Getting ready"}
                  </span>
                </div>
                <strong>{a.name}</strong>
                <div className={s.tags}><span className={s.tag}>{a.type === "stock" ? "Stock" : "Yours"}</span><span className={s.tag}>3D</span></div>
              </a>
            );
          })}
          <div className={s.libCard}>
            <div className={s.libStage}>
              <span className={`${s.libBg} ${s.dashed}`} />
              <span className={s.libCenter}><Icon name="plus" size={22} />Need a different look?</span>
            </div>
            <strong>Request a stock avatar</strong>
            <span className={s.muted} style={{ fontSize: "0.875rem" }}>Ask your pilot contact. More stock avatars are on the way.</span>
          </div>
          <div className={s.libCard} aria-disabled="true">
            <div className={s.libStage}>
              <span className={`${s.libBg} ${s.dashed}`} />
              <span className={s.libCenter}><Icon name="lock" size={22} />Your own likeness</span>
            </div>
            <strong>After the pilot</strong>
            <span className={s.muted} style={{ fontSize: "0.875rem" }}>Only with the person&apos;s consent on record.</span>
          </div>
        </div>

        {picked ? (
          <aside id="detail" className={s.detail} aria-label={`${picked.name} details`}>
            <div className={`${s.detailImg} ${tint(picked.spec)}`}>
              {portrait(picked) && <img src={portrait(picked)!} alt={picked.name} width={640} height={740} />}
            </div>
            <div>
              <h2 className={s.head} style={{ fontSize: "1.75rem" }}>{picked.name}</h2>
              <p className={s.muted} style={{ margin: "0.25rem 0 0" }}>
                {picked.status === "ready" ? "Ready for live talk and video." : "Still being prepared. You can pick it once it is ready."}
              </p>
            </div>
            <dl className={s.facts}>
              <div><dt>Type</dt><dd>{picked.type === "stock" ? "Stock library" : "Your organisation"}</dd></div>
              <div><dt>Languages</dt><dd>{LANGUAGES.map((l) => l.name).join(", ")}</dd></div>
              <div><dt>Modes</dt><dd>Live talk, video</dd></div>
              <div><dt>Used by</dt><dd>{usedBy.length === 0 ? "None of your avatars yet" : usedBy.map((p) => p.name).join(", ")}</dd></div>
            </dl>
            {picked.status === "ready" ? (
              <div style={{ display: "grid", gap: "0.5rem" }}>
                <a className={`${s.btn} ${s.primary} ${s.wide}`} href={`/dashboard/setup?avatar=${picked.id}`}><Icon name="mic" size={16} />Use for live talk</a>
                <a className={`${s.btn} ${s.secondary} ${s.wide}`} href={`/dashboard/setup?avatar=${picked.id}&mode=video`}><Icon name="video" size={16} />Use for videos</a>
              </div>
            ) : (
              <button type="button" className={`${s.btn} ${s.secondary} ${s.wide}`} disabled>Getting ready</button>
            )}
          </aside>
        ) : (
          <div className={s.empty}>No avatars are available yet.</div>
        )}
      </div>
    </div>
  );
}
