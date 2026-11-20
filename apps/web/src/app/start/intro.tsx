"use client";

import { useState } from "react";
import s from "../_app/app.module.css";
import { LogoMark } from "../_landing/icons";

// Public intro carousel (onboarding A, Figma 119:180): three slides, then sign in.
const TILES = [["Teach", "notebook"], ["Inform", "heart"], ["Present", "megaphone"], ["Serve", "bag"]] as const;
const SLIDES = [
  { title: "An avatar that talks with your people.", body: "Lessons, clinic notices, presenters and help desks, answered face to face, any hour.", bg: "sky" },
  { title: "In the languages they speak.", body: "Luganda, Swahili and English, with captions in the same language as every reply.", bg: "sand" },
  { title: "Built on consent.", body: "Stock avatars only during the pilot. Nobody's face or voice is copied without their consent on record.", bg: "sage" },
] as const;

export function Intro() {
  const [i, setI] = useState(0);
  const slide = SLIDES[i];
  const last = i === SLIDES.length - 1;
  return (
    <main className={`${s.root} ${s.intro}`}>
      <div className={s.introCard}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <a className={s.brand} href="/"><LogoMark size={26} />Remwa Avatars</a>
          {!last && <a className={`${s.btn} ${s.sm} ${s.ghost}`} href="/login">Skip</a>}
        </div>

        <div className={s.introStage} aria-hidden="true">
          <div className={`${s.introBg} ${s[slide.bg]}`} />
          {i === 0 && (
            <div className={s.tiles}>
              {TILES.map(([t, prop]) => (
                <div key={t} className={s.tile}><img src={`/landing/v5/props/${prop}.webp`} alt="" width={160} height={160} />{t}</div>
              ))}
            </div>
          )}
          {i === 1 && (
            <>
              <img className={`${s.prop} ${s.float}`} src="/landing/v5/props/chat-bubble.webp" alt="" width={320} height={320}
                style={{ left: "4%", top: "18%", width: "9rem", rotate: "-8deg" }} />
              <img className={`${s.prop} ${s.float}`} src="/landing/v5/props/mic.webp" alt="" width={320} height={320}
                style={{ right: "6%", top: "40%", width: "8.5rem", rotate: "10deg" }} />
              <div style={{ position: "absolute", left: "1.25rem", right: "1.25rem", bottom: "1.25rem", display: "grid", gap: "0.5rem" }}>
                <span className={`${s.bubble} ${s.bubbleDark}`} lang="lg">Oli otya? Nkuyambe ntya leero?</span>
                <span className={s.bubble} lang="sw" style={{ justifySelf: "end" }}>Karibu! Nikusaidie vipi leo?</span>
              </div>
            </>
          )}
          {i === 2 && (
            <>
              <img className={`${s.prop} ${s.float}`} src="/landing/v5/props/shield.webp" alt="" width={320} height={320}
                style={{ left: "50%", top: "22%", width: "11rem", translate: "-50% 0" }} />
              <img className={`${s.prop} ${s.float}`} src="/landing/v5/props/file-text.webp" alt="" width={320} height={320}
                style={{ left: "6%", top: "50%", width: "6.5rem", rotate: "-10deg" }} />
            </>
          )}
        </div>

        <section className={s.introSlide} aria-live="polite">
          <h1 className={s.head}>{slide.title}</h1>
          <p>{slide.body}</p>
        </section>

        <div className={s.introNav}>
          <div className={s.dots} aria-label={`Slide ${i + 1} of ${SLIDES.length}`}>
            {SLIDES.map((x, n) => <span key={x.bg} data-on={n === i} />)}
          </div>
          <div style={{ display: "flex", gap: "0.5rem" }}>
            {i > 0 && <button type="button" className={`${s.btn} ${s.ghost}`} onClick={() => setI(i - 1)}>Back</button>}
            {last
              ? <a className={`${s.btn} ${s.primary}`} href="/signup">Get started</a>
              : <button type="button" className={`${s.btn} ${s.primary}`} onClick={() => setI(i + 1)}>Next</button>}
          </div>
        </div>
      </div>
    </main>
  );
}
