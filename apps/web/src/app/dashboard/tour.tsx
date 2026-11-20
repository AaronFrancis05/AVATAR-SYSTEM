"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import s from "../_app/app.module.css";

// First-visit product tour (onboarding D, Figma "Tour 1 of 4"). Spotlights the real elements
// marked data-tour. Seen-state is a per-browser convenience in localStorage; if storage is
// blocked the tour simply shows again next time. Esc or "Skip tour" closes it.
const STEPS = [
  { target: "prompt", prop: "chat-bubble", title: "Describe the job in plain words",
    body: "Say what the avatar should help with and in which language. You check everything before anyone sees it." },
  { target: "starters", prop: "bulb", title: "Or start from a starter",
    body: "Ready-made jobs for clinics, schools, banks and media. Each one opens the setup with the instructions filled in." },
  { target: "avatars", prop: "notebook", title: "Your avatar library",
    body: "Amara and the other stock avatars live here. An avatar of a real person is made only with their consent." },
  { target: "usage", prop: "calender", title: "Your pilot minutes",
    body: "The pilot includes 30 live minutes a month. Nothing is charged while we are in test mode." },
] as const;
const KEY = "remwa-tour-done";

type Box = { top: number; left: number; width: number; height: number };

export function Tour() {
  const [step, setStep] = useState(-1);
  const [box, setBox] = useState<Box | null>(null);
  const next = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let seen = false;
    try { seen = localStorage.getItem(KEY) === "1"; } catch { /* storage blocked: show the tour */ }
    if (!seen) setStep(0);
  }, []);

  const close = useCallback(() => {
    try { localStorage.setItem(KEY, "1"); } catch { /* ignore */ }
    setStep(-1);
  }, []);

  const measure = useCallback(() => {
    if (step < 0) return;
    const el = document.querySelector<HTMLElement>(`[data-tour="${STEPS[step].target}"]`);
    if (!el) { setBox(null); return; }
    const r = el.getBoundingClientRect();
    setBox({ top: r.top - 8, left: r.left - 8, width: r.width + 16, height: r.height + 16 });
  }, [step]);

  useLayoutEffect(() => {
    if (step < 0) return;
    document.querySelector(`[data-tour="${STEPS[step].target}"]`)?.scrollIntoView({ block: "center", behavior: "instant" });
    measure();
    next.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
      window.removeEventListener("keydown", onKey);
    };
  }, [step, measure, close]);

  if (step < 0) return null;
  const st = STEPS[step];
  const vw = typeof window === "undefined" ? 1200 : window.innerWidth;
  const vh = typeof window === "undefined" ? 800 : window.innerHeight;
  const tipW = Math.min(352, vw - 32);
  let top = box ? box.top + box.height + 56 : vh / 2 - 120;
  let left = box ? box.left + box.width / 2 - tipW / 2 : vw / 2 - tipW / 2;
  if (box && top + 230 > vh) top = Math.max(16, box.top - 260);
  if (box && box.width < 120) { top = Math.min(box.top + 40, vh - 260); left = box.left + box.width + 24; }
  left = Math.max(16, Math.min(left, vw - tipW - 16));

  return (
    <>
      <div className={s.tourScrim} aria-hidden="true">
        {box && <div className={s.tourHole} style={box} />}
      </div>
      <div className={s.tourTip} role="dialog" aria-modal="false" aria-labelledby="tour-title" style={{ top, left }}>
        <img className={`${s.prop} ${s.tipProp}`} src={`/landing/v5/props/${st.prop}.webp`} alt="" width={160} height={160} />
        <p className={s.overline} style={{ color: "var(--primary)" }}>Tip {step + 1} of {STEPS.length}</p>
        <h2 id="tour-title" className={s.head}>{st.title}</h2>
        <p>{st.body}</p>
        <div className={s.dots} aria-hidden="true">{STEPS.map((x, i) => <span key={x.target} data-on={i === step} />)}</div>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <button type="button" className={`${s.btn} ${s.sm} ${s.ghost}`} onClick={close}>Skip tour</button>
          <button ref={next} type="button" className={`${s.btn} ${s.sm} ${s.primary}`}
            onClick={() => (step + 1 < STEPS.length ? setStep(step + 1) : close())}>
            {step + 1 < STEPS.length ? "Next tip" : "Done"}
          </button>
        </div>
      </div>
    </>
  );
}
