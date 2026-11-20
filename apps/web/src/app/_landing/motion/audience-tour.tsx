"use client";

import { useGSAP } from "@gsap/react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useEffect, useRef, useState } from "react";
import s from "../landing.module.css";

gsap.registerPlugin(ScrollTrigger, useGSAP);

// The four audiences (Aaron, 2026-11-19: broaden past one use case). On wide screens the section pins
// and scrolls sideways through one island per card, each island breaking out of its card's top edge.
// Narrow screens and reduced motion get a plain vertical list.
const AUDIENCES = [
  {
    key: "education", tint: "sky", prop: "notebook", over: "Education and training",
    title: "Lessons that answer back.",
    body: "A tutor that explains, quizzes and repeats in the learner's language, in class or at home. Staff induction and training too.",
    uses: ["Revision and practice", "Staff induction", "Explainer videos"],
    lang: "ENGLISH", line: "Today: how plants make food from light.",
  },
  {
    key: "health", tint: "sage", prop: "heart", over: "Health and public info",
    title: "A front desk that never tires.",
    body: "Opening hours, directions and how to prepare for a visit, answered out loud. Campaign messages for clinics, NGOs and councils.",
    uses: ["Clinic reception", "Health campaigns", "Public notices"],
    lang: "LUGANDA", line: "Oli otya? Nkuyambe ntya leero?",
  },
  {
    key: "media", tint: "clay", prop: "megaphone", over: "Media and marketing",
    title: "A presenter, ready on cue.",
    body: "Turn a script into a captioned video for news, ads, product launches and social posts, with content credentials attached.",
    uses: ["News readers", "Product videos", "Event promos"],
    lang: "SWAHILI", line: "Habari! Nikusaidie vipi leo?",
  },
  {
    key: "service", tint: "sand", prop: "bag", over: "Customer service",
    title: "Help at the counter, any hour.",
    body: "Banks, telecoms and shops answer common questions on a kiosk, a website or a shared link, and hand over to staff when needed.",
    uses: ["Bank branches", "Telecom help", "Shops and markets"],
    lang: "SWAHILI", line: "Karibu! Nikusaidie vipi leo?",
  },
] as const;

// Looping clips (infra/modal/audience_app.py): VP9 WebM with alpha. Safari plays WebM but drops the
// alpha (a black box), and reduced motion wants stills, so both keep the image, which is also the poster.
function canPlayClips() {
  const ua = navigator.userAgent;
  const safari = /safari/i.test(ua) && !/chrome|chromium|crios|edg|android|fxios|firefox/i.test(ua);
  return !safari && !matchMedia("(prefers-reduced-motion: reduce)").matches &&
    document.createElement("video").canPlayType('video/webm; codecs="vp9"') !== "";
}

export function AudienceTour() {
  const root = useRef<HTMLElement>(null);
  const [clips, setClips] = useState(false);
  useEffect(() => { setClips(canPlayClips()); }, []);

  // Play only the clips on screen.
  useEffect(() => {
    if (!clips) return;
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        const v = e.target as HTMLVideoElement;
        if (e.isIntersecting) v.play().catch(() => {}); else v.pause();
      }
    }, { rootMargin: "200px" });
    root.current!.querySelectorAll("video").forEach((v) => io.observe(v));
    return () => io.disconnect();
  }, [clips]);

  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add("(min-width: 960px) and (prefers-reduced-motion: no-preference)", () => {
      const track = root.current!.querySelector<HTMLElement>(`.${s.tourTrack}`)!;
      const distance = () => track.scrollWidth - window.innerWidth;
      const tween = gsap.to(track, {
        x: () => -distance(), ease: "none",
        scrollTrigger: {
          trigger: root.current, pin: true, start: "top top", end: () => `+=${distance()}`,
          scrub: 0.8, invalidateOnRefresh: true,
        },
      });
      gsap.utils.toArray<HTMLElement>(`.${s.tourIsland}`, root.current).forEach((el) => {
        gsap.fromTo(el, { yPercent: 4, rotate: -3 }, {
          yPercent: -6, rotate: 2, ease: "none",
          scrollTrigger: { trigger: el, containerAnimation: tween, start: "left right", end: "right left", scrub: true },
        });
      });
      gsap.utils.toArray<HTMLElement>(`.${s.tourProp}`, root.current).forEach((el) => {
        gsap.fromTo(el, { y: 60, rotate: -20 }, {
          y: -40, rotate: 18, ease: "none",
          scrollTrigger: { trigger: el, containerAnimation: tween, start: "left right", end: "right left", scrub: true },
        });
      });
    });
    return () => mm.revert();
  }, { scope: root, dependencies: [clips], revertOnUpdate: true });

  return (
    <section ref={root} id="audiences" className={s.tour} aria-labelledby="tour-title">
      <div className={s.tourTrack}>
        <div className={s.tourIntro}>
          <p className={s.overline}>Who it is for</p>
          <h2 id="tour-title" className={`${s.head} ${s.h2}`}>One avatar.<br />Four kinds of work.</h2>
          <p className={s.note}>The same avatar, voice and languages, set up for the room it works in. Keep scrolling.</p>
        </div>
        {AUDIENCES.map((a) => (
          <article key={a.key} className={`${s.tourCard} ${s[a.tint]}`} aria-labelledby={`aud-${a.key}`}>
            <div className={s.tourMedia}>
              {clips
                ? <video className={s.tourIsland} src={`/landing/v5/clips/${a.key}.webm`} poster={`/landing/v5/${a.key}.webp`}
                    width={800} height={800} muted loop playsInline preload="metadata" aria-hidden="true" />
                : <img className={s.tourIsland} src={`/landing/v5/${a.key}.webp`} width={1000} height={1000} alt="" loading="lazy" />}
              <img className={s.tourProp} src={`/landing/v5/props/${a.prop}.webp`} width={320} height={320} alt="" loading="lazy" />
              <p className={s.tourCaption}>
                <span className={s.liveDot} aria-hidden="true" />
                <span className={s.overline}>LIVE · {a.lang}</span>
                <span>{a.line}</span>
              </p>
            </div>
            <div className={s.tourCopy}>
              <p className={s.overline}>{a.over}</p>
              <h3 id={`aud-${a.key}`} className={`${s.head} ${s.h3}`}>{a.title}</h3>
              <p>{a.body}</p>
              <ul className={s.chips}>{a.uses.map((u) => <li key={u}>{u}</li>)}</ul>
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
