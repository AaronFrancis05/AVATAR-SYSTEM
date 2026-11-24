"use client";

import dynamic from "next/dynamic";
import { useActionState, useState } from "react";
import s from "../../_app/app.module.css";
import { Icon } from "../../_landing/icons";
import { savePersona, type SetupState } from "./actions";

// three.js and LiveKit run in the browser only, and only this step needs them.
const LiveTalk = dynamic(() => import("../talk/live-talk").then((m) => m.LiveTalk), { ssr: false });

// First avatar setup (onboarding C, Figma 125:120). Steps 1 to 3 are one form that saves the
// persona (FR-PER-01); steps 4 and 5 only open once it is saved. Fields stay mounted while
// hidden so the last step submits all of them.

type Avatar = { id: string; name: string; ready: boolean; portrait: string | null; spec: string | null };
type Voice = { id: string; name: string; language: string };
type Lang = "lg" | "sw" | "en";
type Initial = {
  persona: string | null; name: string; avatar_id: string; voice_id: string; language: string;
  system_prompt: string; greeting: string; mode: "live" | "video";
};

const LANGS: { code: Lang; name: string; hello: string }[] = [
  { code: "lg", name: "Luganda", hello: "Oli otya? Nkuyambe ntya leero?" },
  { code: "sw", name: "Swahili", hello: "Karibu! Nikusaidie vipi leo?" },
  { code: "en", name: "English", hello: "Hello, how can I help you today?" },
];
const STEPS = [
  ["Avatar", "Who people see"],
  ["Voice and language", "How it sounds"],
  ["Instructions", "What it does"],
  ["Test", "Hear the greeting"],
  ["Share", "Put it to work"],
] as const;

export function SetupWizard({ avatars, voices, initial, startStep }: {
  avatars: Avatar[]; voices: Voice[]; initial: Initial; startStep: number;
}) {
  const [step, setStep] = useState(startStep);
  const [problem, setProblem] = useState<string | null>(null);
  const [state, action, pending] = useActionState<SetupState, FormData>(savePersona, {});
  const [v, setV] = useState(initial);
  const saved = Boolean(initial.persona);
  const set = (k: keyof Initial) => (e: { target: { value: string } }) => setV((x) => ({ ...x, [k]: e.target.value }));

  const avatar = avatars.find((a) => a.id === v.avatar_id);
  const lang = LANGS.find((l) => l.code === v.language) ?? LANGS[2];
  // Voices that speak the chosen language; every voice if none does yet.
  const speaks = (code: string) => voices.filter((x) => x.language === code);
  const choices = speaks(v.language).length ? speaks(v.language) : voices;

  function pickLanguage(code: Lang) {
    // Keep a greeting the user wrote; swap only our own default for the new language. Keep the
    // voice if it speaks the new language, else take the first one that does.
    setV((x) => {
      const fit = speaks(code);
      const voice_id = fit.some((f) => f.id === x.voice_id) ? x.voice_id : (fit[0]?.id ?? x.voice_id);
      return { ...x, language: code, voice_id, greeting: LANGS.some((l) => l.hello === x.greeting) || !x.greeting ? LANGS.find((l) => l.code === code)!.hello : x.greeting };
    });
  }
  function check(i: number): string | null {
    if (i === 0 && !avatar?.ready) return "Pick an avatar that is ready.";
    if (i === 1 && !v.voice_id) return "Pick a voice.";
    return null;
  }
  function go(to: number) {
    if (to > 2 && !saved) return;
    const err = to > step ? check(step) : null;
    setProblem(err);
    if (!err) { setStep(to); window.scrollTo({ top: 0 }); }
  }

  const snippet = v.mode === "video"
    ? `curl -X POST https://<your-host>/api/v1/videos \\\n  -H "Authorization: Bearer $REMWA_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '{"persona_id": "${initial.persona}", "script": "Your script here"}'`
    : `curl -X POST https://<your-host>/api/v1/sessions \\\n  -H "Authorization: Bearer $REMWA_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d '{"persona_id": "${initial.persona}", "mode": "3d"}'`;

  return (
    <div className={`${s.wizard} ${step === 3 ? s.wizardWide : ""}`}>
      <nav className={s.stepper} aria-label="Setup steps">
        <p className={s.overline}>New avatar</p>
        <ol>
          {STEPS.map(([t, sub], i) => {
            const locked = i > 2 && !saved;
            return (
              <li key={t} aria-current={i === step ? "step" : undefined} className={i < step || (i <= 2 && saved && i !== step) ? s.stepDone : undefined}>
                <span className={s.stepNo}>{i < step ? <Icon name="check" size={14} /> : i + 1}</span>
                <button type="button" onClick={() => go(i)} disabled={locked}
                  style={{ all: "unset", cursor: locked ? "not-allowed" : "pointer", opacity: locked ? 0.55 : 1 }}>
                  <strong style={{ fontSize: "0.9375rem" }}>{t}</strong>
                  <small>{locked ? "After you save" : sub}</small>
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      <div className={s.wizMain}>
        <p className={s.overline} style={{ color: "var(--primary)" }}>Step {step + 1} of 5</p>
        <form action={action} noValidate style={{ display: step <= 2 ? "flex" : "none", flexDirection: "column", flex: 1 }}
          onSubmit={(e) => { const err = check(0) ?? check(1); if (err) { e.preventDefault(); setProblem(err); } }}>
          {v.persona && <input type="hidden" name="persona" value={v.persona} />}

          <fieldset hidden={step !== 0} className={s.formBody} style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className={`${s.head} ${s.stepTitle}`} style={{ marginBottom: "0.5rem" }}>Pick the avatar people will see.</legend>
            <div className={s.options} style={{ paddingTop: "3rem" }}>
              {avatars.map((a) => (
                <label key={a.id} className={s.option} style={{ paddingTop: "12rem", opacity: a.ready ? 1 : 0.6, cursor: a.ready ? "pointer" : "not-allowed" }}>
                  <input type="radio" name="avatar_id" value={a.id} disabled={!a.ready} checked={v.avatar_id === a.id} onChange={set("avatar_id")} />
                  <span aria-hidden="true" className={a.spec === "AV-02" ? s.sage : s.sand}
                    style={{ position: "absolute", inset: "2.5rem 0.75rem auto", height: "9rem", borderRadius: 16 }} />
                  {a.portrait && <img src={a.portrait} alt="" width={200} height={230}
                    style={{ position: "absolute", left: "50%", top: "-1.5rem", translate: "-50% 0", width: "10rem", height: "auto" }} />}
                  {a.ready && <span className={s.optCheck} aria-hidden="true"><Icon name="check" size={14} /></span>}
                  <strong>{a.name}</strong>
                  <span>{a.ready ? "Ready for live talk and video" : "Getting ready, available soon"}</span>
                </label>
              ))}
            </div>
            {avatars.length === 0 && <p className={s.notice}>No avatars are ready yet.</p>}
          </fieldset>

          <fieldset hidden={step !== 1} className={s.formBody} style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className={`${s.head} ${s.stepTitle}`} style={{ marginBottom: "0.5rem" }}>Choose how it sounds.</legend>
            <div className={s.field}>
              <span style={{ fontWeight: 700, fontSize: "0.875rem" }} id="lang-label">Language it listens and answers in</span>
              <div className={s.seg} role="radiogroup" aria-labelledby="lang-label">
                {LANGS.map((l) => (
                  <label key={l.code}><input type="radio" name="language" value={l.code} checked={v.language === l.code} onChange={() => pickLanguage(l.code)} />{l.name}</label>
                ))}
              </div>
            </div>
            <div className={s.field}>
              <label htmlFor="voice_id">Voice</label>
              <select id="voice_id" name="voice_id" className={s.input} value={v.voice_id} onChange={set("voice_id")}>
                {voices.length === 0 && <option value="">No voices ready</option>}
                {choices.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </select>
            </div>
            {speaks(v.language).length === 0 && voices.length > 0 && (
              <p className={s.notice}>
                There is no {lang.name} voice yet, so replies in {lang.name} are spoken with the voice above. Captions
                still follow {lang.name}.
              </p>
            )}
          </fieldset>

          <fieldset hidden={step !== 2} className={s.formBody} style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className={`${s.head} ${s.stepTitle}`} style={{ marginBottom: "0.5rem" }}>Tell it what to do.</legend>
            <div className={s.field}>
              <label htmlFor="name">Name</label>
              <input id="name" name="name" className={s.input} maxLength={200} value={v.name} onChange={set("name")}
                placeholder="For example, Front desk helper" />
            </div>
            <div className={s.field}>
              <label htmlFor="system_prompt">Instructions</label>
              <textarea id="system_prompt" name="system_prompt" className={s.input} maxLength={20000} value={v.system_prompt} onChange={set("system_prompt")}
                placeholder="Who it serves, what it should help with, what it must never do." />
              <span className={s.muted} style={{ fontSize: "0.8125rem" }}>Uploading documents for it to answer from comes after the pilot.</span>
            </div>
            <div className={s.field}>
              <label htmlFor="greeting">First thing it says</label>
              <input id="greeting" name="greeting" className={s.input} maxLength={2000} value={v.greeting} onChange={set("greeting")} lang={v.language} />
            </div>
          </fieldset>

          {(problem || state.error) && step <= 2 && <p className={s.error} role="alert" style={{ marginTop: "1rem" }}>{problem ?? state.error}</p>}
          <div className={s.formNav}>
            {step > 0 ? <button type="button" className={`${s.btn} ${s.ghost}`} onClick={() => go(step - 1)}>Back</button> : <a className={`${s.btn} ${s.ghost}`} href="/dashboard">Cancel</a>}
            {step < 2
              ? <button key="next" type="button" className={`${s.btn} ${s.primary}`} onClick={() => go(step + 1)}>Continue</button>
              : <button key="submit" type="submit" className={`${s.btn} ${s.primary}`} disabled={pending}>{pending ? "Saving…" : saved ? "Save changes" : "Save avatar"}</button>}
          </div>
        </form>

        {step === 3 && (
          <section style={{ flex: 1, display: "flex", flexDirection: "column", gap: "0.875rem" }}>
            <h1 className={`${s.head} ${s.stepTitle}`}>Test it.</h1>
            <p className={s.muted} style={{ margin: 0 }}>
              Saved. Talk to {v.name} here before you share it. It opens with &ldquo;<span lang={v.language}>{v.greeting || lang.hello}</span>&rdquo;
            </p>
            {initial.persona && <LiveTalk personaId={initial.persona} spec={avatar?.spec ?? null} name={v.name} language={initial.language} />}
            <div className={s.formNav}>
              <button type="button" className={`${s.btn} ${s.ghost}`} onClick={() => go(2)}>Edit instructions</button>
              <button type="button" className={`${s.btn} ${s.primary}`} onClick={() => go(4)}>Continue</button>
            </div>
          </section>
        )}

        {step === 4 && (
          <section style={{ flex: 1, display: "flex", flexDirection: "column", gap: "0.875rem" }}>
            <h1 className={`${s.head} ${s.stepTitle}`}>Put it to work.</h1>
            <p className={s.muted} style={{ margin: 0 }}>
              {v.mode === "video"
                ? "Send a script from your server and get a video back."
                : "Start a live session from your server, then hand the join token to the browser."}
            </p>
            <div className={s.field}>
              <span style={{ fontWeight: 700, fontSize: "0.875rem" }}>Persona ID</span>
              <code className={`${s.mono} ${s.card}`} style={{ overflowWrap: "anywhere" }}>{initial.persona}</code>
            </div>
            <pre className={s.code}><code>{snippet}</code></pre>
            <p className={s.muted} style={{ margin: 0, fontSize: "0.875rem" }}>Keys stay on your server. Never put one in a web page.</p>
            <div className={s.formNav}>
              <a className={`${s.btn} ${s.ghost}`} href="/dashboard">Back to home</a>
              <a className={`${s.btn} ${s.primary}`} href="/dashboard/keys"><Icon name="key" size={16} />Get an API key</a>
            </div>
          </section>
        )}
      </div>

      {step !== 3 && <aside className={`${s.preview} ${avatar?.spec === "AV-02" ? s.sage : s.sand}`} aria-label="Preview">
        <div className={s.bubbles}>
          <span className={`${s.bubble} ${s.bubbleDark}`}>
            <span className={s.overline} style={{ display: "block" }}>{v.name || "Your avatar"} · {lang.name}</span>
            <span lang={v.language}>{v.greeting || lang.hello}</span>
          </span>
          {v.system_prompt && <span className={s.bubble} style={{ whiteSpace: "pre-line" }}>{v.system_prompt.slice(0, 140)}{v.system_prompt.length > 140 ? "…" : ""}</span>}
        </div>
        {avatar?.portrait && <img className={s.previewImg} src={avatar.portrait} alt={`${avatar.name}, the avatar you picked`} width={640} height={740} />}
      </aside>}
    </div>
  );
}
