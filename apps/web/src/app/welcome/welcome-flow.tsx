"use client";

import { useActionState, useRef, useState } from "react";
import s from "../_app/app.module.css";
import { Icon, LogoMark } from "../_landing/icons";
import { finishWelcome, type WelcomeState } from "./actions";

// One form across four steps, so the last step submits every answer; earlier steps are hidden,
// not unmounted. Each step checks its own answers before moving on.
const USE_CASES = [
  ["education", "Education and training", "Lessons, revision, staff induction", "notebook"],
  ["health", "Health and public info", "Clinic front desk, campaigns, notices", "heart"],
  ["media", "Media and marketing", "Presenters, ads, product videos", "megaphone"],
  ["service", "Customer service", "Banks, telecoms, shops, help desks", "bag"],
] as const;
const LANGS = [
  ["lg", "Luganda", "Oli otya? Nkuyambe ntya leero?"],
  ["sw", "Swahili", "Karibu! Nikusaidie vipi leo?"],
  ["en", "English", "Hello, how can I help you today?"],
] as const;
const COUNTRIES = [["UG", "Uganda"], ["KE", "Kenya"], ["TZ", "Tanzania"], ["RW", "Rwanda"], ["", "Somewhere else"]] as const;
const SIZES = [["1", "Just me"], ["2-10", "2 to 10"], ["11-50", "11 to 50"], ["50+", "More than 50"]] as const;
const STEPS = [
  { title: "What will you use Remwa Avatars for?", sub: "Pick all that fit. We suggest starter jobs for each.", art: "sky" },
  { title: "Which languages do your people speak?", sub: "Your avatar listens and answers in these. Captions follow the same language.", art: "sand" },
  { title: "Tell us about your organisation.", sub: "So the avatar can introduce itself properly. You become the owner.", art: "sage" },
  { title: "Pick your first avatar.", sub: "Start with one of ours. You can add more, or ask for a new one, later.", art: "clay" },
] as const;
const ART: Record<string, [string, number, number, number, number][]> = { // prop, left %, top %, width rem, rotate
  sky: [["notebook", 10, 16, 11, -10], ["heart", 56, 30, 9.5, 8], ["megaphone", 12, 54, 10.5, 6], ["bag", 58, 64, 9.5, -6]],
  sand: [["chat-bubble", 8, 14, 11.5, -8], ["mic", 56, 38, 10, 10], ["calender", 14, 62, 10, -6]],
  sage: [["map-pin", 34, 10, 11, 0], ["computer", 6, 40, 12, -6], ["link", 56, 60, 10, 8]],
  clay: [["rocket", 60, 8, 8.5, 12], ["star", 10, 16, 6, -10]],
};

type Stock = { id: string; name: string; ready: boolean; portrait: string | null; spec: string | null };

export function WelcomeFlow({ avatars }: { avatars: Stock[] }) {
  const [step, setStep] = useState(0);
  const [problem, setProblem] = useState<string | null>(null);
  const [state, action, pending] = useActionState<WelcomeState, FormData>(finishWelcome, {});
  const form = useRef<HTMLFormElement>(null);
  const firstReady = avatars.find((a) => a.ready);

  function check(i: number): string | null {
    const f = new FormData(form.current!);
    if (i === 1 && f.getAll("languages").length === 0) return "Pick at least one language.";
    if (i === 2 && !String(f.get("org_name") ?? "").trim()) return "Enter your organisation's name.";
    return null;
  }
  function go(to: number) {
    const err = to > step ? check(step) : null;
    setProblem(err);
    if (!err) { setStep(to); window.scrollTo({ top: 0 }); }
  }
  const st = STEPS[step];

  return (
    <div className={`${s.root} ${s.split}`}>
      <form ref={form} action={action} className={s.form} noValidate
        onSubmit={(e) => { const err = check(2); if (err) { e.preventDefault(); setProblem(err); setStep(2); } }}>
        <div className={s.formTop}>
          <a className={s.brand} href="/" aria-label="Remwa Avatars home"><LogoMark size={28} /><span className={s.brandText}>Remwa Avatars</span></a>
          <button type="submit" form="signout" className={`${s.btn} ${s.sm} ${s.ghost}`}>Not you? Sign out</button>
        </div>
        <div className={s.progress}>
          <p className={s.overline} style={{ color: "var(--primary)" }}>Step {step + 1} of 4</p>
          <div className={s.bars} aria-hidden="true">{STEPS.map((x, i) => <span key={x.art} data-on={i <= step} />)}</div>
        </div>
        <h1 className={`${s.head} ${s.stepTitle}`}>{st.title}</h1>
        <p className={s.stepSub}>{st.sub}</p>

        <fieldset hidden={step !== 0} className={s.formBody} style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="sr-only">Use cases</legend>
          <div className={s.options}>
            {USE_CASES.map(([key, name, ex, prop]) => (
              <label key={key} className={s.option}>
                <input type="checkbox" name="use_cases" value={key} />
                <img className={`${s.prop} ${s.optProp}`} src={`/landing/v5/props/${prop}.webp`} alt="" width={160} height={160} />
                <span className={s.optCheck} aria-hidden="true"><Icon name="check" size={14} /></span>
                <strong>{name}</strong><span>{ex}</span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset hidden={step !== 1} className={s.formBody} style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="sr-only">Languages</legend>
          {LANGS.map(([code, name, hello]) => (
            <label key={code} className={s.row}>
              <div><strong>{name}</strong><span className={s.muted} lang={code}>{hello}</span></div>
              <input type="checkbox" name="languages" value={code} defaultChecked role="switch" />
            </label>
          ))}
          <p className={s.muted} style={{ margin: 0 }}>More languages come after the pilot.</p>
        </fieldset>

        <fieldset hidden={step !== 2} className={s.formBody} style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="sr-only">Organisation</legend>
          <div className={s.field}>
            <label htmlFor="org_name">Organisation name</label>
            <input id="org_name" name="org_name" className={s.input} maxLength={200} autoComplete="organization" placeholder="For example, Kampala Road Clinic" />
          </div>
          <div className={s.field}>
            <label htmlFor="country">Country</label>
            <select id="country" name="country" className={s.input} defaultValue="UG">
              {COUNTRIES.map(([c, n]) => <option key={n} value={c}>{n}</option>)}
            </select>
          </div>
          <div className={s.field}>
            <span style={{ fontWeight: 700, fontSize: "0.875rem" }} id="size-label">How many people will use the workspace?</span>
            <div className={s.seg} role="radiogroup" aria-labelledby="size-label">
              {SIZES.map(([v, l]) => <label key={v}><input type="radio" name="team_size" value={v} defaultChecked={v === "2-10"} />{l}</label>)}
            </div>
          </div>
        </fieldset>

        <fieldset hidden={step !== 3} className={s.formBody} style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="sr-only">First avatar</legend>
          <div className={s.options} style={{ paddingTop: "3rem" }}>
            {avatars.map((a) => (
              <label key={a.id} className={s.option} style={{ paddingTop: "13rem", opacity: a.ready ? 1 : 0.6, cursor: a.ready ? "pointer" : "not-allowed" }}>
                <input type="radio" name="starter_avatar" value={a.id} disabled={!a.ready} defaultChecked={a.id === firstReady?.id} />
                <span aria-hidden="true" className={a.spec === "AV-02" ? s.sage : s.sand}
                  style={{ position: "absolute", inset: "2.5rem 0.75rem auto", height: "10rem", borderRadius: 16 }} />
                {a.portrait && <img src={a.portrait} alt="" width={200} height={230}
                  style={{ position: "absolute", left: "50%", top: "-1.5rem", translate: "-50% 0", width: "11rem", height: "auto" }} />}
                {a.ready && <span className={s.optCheck} aria-hidden="true"><Icon name="check" size={14} /></span>}
                <strong>{a.name}</strong>
                <span>{a.ready ? "Ready for live talk and video" : "Getting ready, available soon"}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {(problem || state.error) && <p className={s.error} role="alert">{problem ?? state.error}</p>}
        <div className={s.formNav}>
          {step > 0 ? <button type="button" className={`${s.btn} ${s.ghost}`} onClick={() => go(step - 1)}>Back</button> : <span />}
          {step < 3
            ? <button key="next" type="button" className={`${s.btn} ${s.primary}`} onClick={() => go(step + 1)}>Continue</button>
            : <button key="submit" type="submit" className={`${s.btn} ${s.primary}`} disabled={pending}>{pending ? "Creating…" : "Create my workspace"}</button>}
        </div>
      </form>

      <form id="signout" action="/auth/signout" method="post" hidden />
      <div className={`${s.art} ${s[st.art]}`} aria-hidden="true">
        <div className={s.artNote}>
          <p><strong>{["You can change this any time", "Captions in every language", "One workspace per team", "Next: tell it what to do"][step]}</strong></p>
          <p className={s.muted} style={{ fontSize: "0.875rem" }}>
            {["It only shapes your starter jobs.", "Every reply is captioned in the language it is spoken in.", "Invites for teammates come after the pilot.", "Takes about five minutes."][step]}
          </p>
        </div>
        {ART[st.art].map(([prop, l, t, w, r]) => (
          <img key={prop} className={`${s.prop} ${s.float}`} src={`/landing/v5/props/${prop}.webp`} alt="" width={320} height={320}
            style={{ left: `${l}%`, top: `${t}%`, width: `${w}rem`, rotate: `${r}deg` }} />
        ))}
        {step === 3 && firstReady?.portrait && (
          <img src={firstReady.portrait} alt="" width={640} height={740}
            style={{ position: "absolute", bottom: 0, left: "50%", translate: "-50% 0", width: "min(88%, 30rem)", height: "auto" }} />
        )}
      </div>
    </div>
  );
}
