"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import s from "./landing.module.css";

// The studio-desk hero (Figma motion spec 90:542). Three modes, picked on the client:
//   full  : intro plays once, then the 9 s loop; scrolling pins the card and scrubs 45 frames down
//           onto the phone, where the session UI fades in over the screen.
//   loop  : under 768 px, the loop only, cropped 4:5 on the phone.
//   still : prefers-reduced-motion, loop frame 150 with captions visible, nothing moves.
// The server renders the still, so the first paint never waits on video.
type Mode = "still" | "loop" | "full";

const BASE = "/landing/hero";
const FRAMES = 45;
const frameUrl = (i: number) => `${BASE}/scroll/${String(i + 1).padStart(4, "0")}.webp`;

export function HeroScene() {
  const [mode, setMode] = useState<Mode>("still");
  const [introDone, setIntroDone] = useState(false);
  const [paused, setPaused] = useState(false);
  const [progress, setProgress] = useState(0);
  const runway = useRef<HTMLDivElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const intro = useRef<HTMLVideoElement>(null);
  const loop = useRef<HTMLVideoElement>(null);
  const frames = useRef<HTMLImageElement[]>([]);
  const drawn = useRef(-1);

  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
    const narrow = window.matchMedia("(max-width: 48rem)");
    const pick = () => setMode(reduce.matches ? "still" : narrow.matches ? "loop" : "full");
    pick();
    reduce.addEventListener("change", pick);
    narrow.addEventListener("change", pick);
    return () => {
      reduce.removeEventListener("change", pick);
      narrow.removeEventListener("change", pick);
    };
  }, []);

  const draw = useCallback((i: number) => {
    const c = canvas.current;
    const img = frames.current[i];
    if (!c || !img?.complete || !img.naturalWidth || drawn.current === i) return;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.round(c.clientWidth * dpr);
    const h = Math.round(c.clientHeight * dpr);
    if (c.width !== w || c.height !== h) {
      c.width = w;
      c.height = h;
    }
    ctx.drawImage(img, 0, 0, w, h); // the card is exactly 16:9, like the frames
    drawn.current = i;
  }, []);

  // full mode: preload the scrub frames once the loop is playing, then follow the scroll
  useEffect(() => {
    if (mode !== "full") return;
    let raf = 0;
    const onScroll = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const r = runway.current;
        const c = card.current;
        if (!r || !c) return;
        const top = parseFloat(getComputedStyle(c).top) || 0;
        const travel = r.offsetHeight - c.offsetHeight;
        const p = Math.min(1, Math.max(0, (top - r.getBoundingClientRect().top) / travel));
        setProgress(p);
        if (p > 0) {
          if (!frames.current.length) load();
          draw(Math.round(p * (FRAMES - 1)));
        }
      });
    };
    const load = () => {
      frames.current = Array.from({ length: FRAMES }, (_, i) => {
        const img = new Image();
        img.decoding = "async";
        img.src = frameUrl(i);
        img.onload = () => onScroll();
        return img;
      });
    };
    const idle = window.setTimeout(() => !frames.current.length && load(), 2500);
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    onScroll();
    return () => {
      window.clearTimeout(idle);
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    };
  }, [mode, draw]);

  // the loop rests while the canvas covers it, and when the visitor pauses
  const covered = mode === "full" && progress > 0.05;
  useEffect(() => {
    const v = loop.current;
    if (!v) return;
    if (paused || covered || (mode === "full" && !introDone)) v.pause();
    else void v.play().catch(() => {});
  }, [paused, covered, introDone, mode]);
  useEffect(() => {
    const v = intro.current;
    if (!v) return;
    if (paused) v.pause();
    else void v.play().catch(() => setIntroDone(true));
  }, [paused, mode]);

  const canvasOpacity = mode === "full" ? Math.min(1, progress / 0.05) : 0;
  const sessionOpacity = mode === "full" ? Math.max(0, (progress - 0.88) / 0.12) : 0;

  return (
    <div ref={runway} className={`${s.runway} ${mode === "full" ? s.runwayActive : ""}`}>
      <div
        ref={card}
        className={s.card}
        role="img"
        aria-label="A studio desk seen from above: a blue cutting mat, a microphone, a script, a consent card, a film slate and tape labels reading Luganda, Swahili and English. In the middle a phone shows a live avatar session speaking Luganda with captions."
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img className={s.layer} src={`${BASE}/hero-still-reduced-motion.webp`} alt="" />
        {mode !== "still" && (
          <video
            ref={loop}
            className={s.layer}
            muted
            playsInline
            loop
            preload="auto"
            poster={mode === "loop" ? `${BASE}/hero-poster-mobile.webp` : `${BASE}/hero-poster.webp`}
            autoPlay={mode === "loop"}
            aria-hidden="true"
          >
            <source src={`${BASE}/hero-loop.webm`} type="video/webm" />
            <source src={`${BASE}/hero-loop.mp4`} type="video/mp4" />
          </video>
        )}
        {mode === "full" && !introDone && (
          <video
            ref={intro}
            className={s.layer}
            muted
            playsInline
            autoPlay
            preload="auto"
            poster={`${BASE}/hero-poster.webp`}
            onEnded={() => setIntroDone(true)}
            aria-hidden="true"
          >
            <source src={`${BASE}/intro.webm`} type="video/webm" />
            <source src={`${BASE}/intro.mp4`} type="video/mp4" />
          </video>
        )}
        {mode === "full" && (
          <canvas ref={canvas} className={`${s.layer} ${s.canvas}`} style={{ opacity: canvasOpacity }} aria-hidden="true" />
        )}
        {mode === "full" && (
          <div
            className={`${s.session} ${sessionOpacity > 0.5 ? s.sessionOn : ""}`}
            style={{ opacity: sessionOpacity }}
            aria-hidden={sessionOpacity < 0.5}
          >
            <div className={s.sessionInner}>
            <div className={s.sessionBar}>
              <span>LIVE · LUGANDA</span>
              <span>AI</span>
            </div>
            <div className={s.sessionInset}>
              <div className={s.wave} aria-hidden="true">
                {[0.1, 0.5, 0.2, 0.8, 0.35, 0, 0.65, 0.25, 0.9, 0.45].map((d, i) => (
                  <i key={i} style={{ animationDelay: `-${d}s` }} />
                ))}
              </div>
              Speaking
            </div>
            <a className={s.sessionTalk} href="/login" tabIndex={sessionOpacity > 0.5 ? 0 : -1}>
              Talk to it in the pilot
            </a>
            <p className={s.sessionCaption} lang="lg">
              Oli otya? Nkuyambe ntya leero?
              <small lang="en">How are you? How can I help today?</small>
            </p>
            </div>
          </div>
        )}
        <span className={`${s.chip} ${s.tl} ${s.badge} ${s.badgeLive}`}>LIVE · LUGANDA</span>
        <span className={`${s.chip} ${s.tr} ${s.aiLabel}`}>
          <b>AI</b> AI avatar · not a real person
        </span>
        <span className={`${s.chip} ${s.bl}`}>
          {mode !== "still" && (
            <button type="button" className={s.pause} onClick={() => setPaused((p) => !p)} aria-pressed={paused}>
              {paused ? "Play" : "Pause"}
            </button>
          )}
          <span className={`${s.pill} ${s.mono}`}>Studio desk · 9 s loop · rendered in Blender</span>
        </span>
        {mode === "full" && progress < 0.05 && (
          <span className={`${s.chip} ${s.br} ${s.pillInk}`}>Scroll: the camera drops into the phone</span>
        )}
      </div>
      {mode === "full" && <div className={s.spacer} aria-hidden="true" />}
    </div>
  );
}
