"use client";

import { useGSAP } from "@gsap/react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useRef } from "react";
import s from "../landing.module.css";

gsap.registerPlugin(ScrollTrigger, useGSAP);

// Hero stage, landing v5: the four audience islands (Blender, render_audience_scenes.py, Poly Haven props)
// with 3D props (3dicons, CC0) floating at different depths. Load: islands rise, props pop in.
// Idle: props bob. Scroll: the islands push in and the props fly past the camera, deeper ones faster.
const PROPS = [
  { name: "chat-bubble", x: 9, y: 2, size: 8.5, depth: 1.2, rot: -10 },
  { name: "notebook", x: -1, y: 34, size: 7, depth: 0.7, rot: 8 },
  { name: "heart", x: 34, y: 4, size: 6, depth: 0.5, rot: 6 },
  { name: "megaphone", x: 60, y: 0, size: 7.5, depth: 0.9, rot: -8 },
  { name: "bag", x: 94, y: 30, size: 7, depth: 1.1, rot: 10 },
  { name: "mic", x: 82, y: 6, size: 6.5, depth: 0.6, rot: 12 },
] as const;

export function HeroStage() {
  const root = useRef<HTMLDivElement>(null);

  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add("(prefers-reduced-motion: no-preference)", () => {
      const islands = root.current!.querySelector(`.${s.islands}`);
      const props = gsap.utils.toArray<HTMLElement>(`.${s.prop}`, root.current);
      gsap.from(islands, { y: 80, scale: 0.94, opacity: 0, duration: 1.4, ease: "expo.out" });
      gsap.from(props, { scale: 0, opacity: 0, duration: 0.9, ease: "back.out(1.8)", stagger: 0.08, delay: 0.35 });
      props.forEach((el, i) => {
        gsap.to(el.firstElementChild, {
          y: i % 2 ? 12 : -12, rotation: `+=${i % 2 ? 4 : -4}`, duration: 2.4 + i * 0.35,
          ease: "sine.inOut", yoyo: true, repeat: -1,
        });
      });
      const tl = gsap.timeline({
        scrollTrigger: { trigger: root.current, start: "top 70%", end: "bottom top", scrub: 0.6 },
      });
      tl.to(islands, { scale: 1.14, yPercent: -6, ease: "none" }, 0);
      props.forEach((el) => {
        const depth = Number(el.dataset.depth);
        const side = Number(el.dataset.x) < 50 ? -1 : 1;
        tl.to(el, { yPercent: -160 * depth, xPercent: side * 45 * depth, scale: 1 + depth * 0.35, ease: "none" }, 0);
      });
    });
    return () => mm.revert();
  }, { scope: root });

  return (
    <div ref={root} className={s.stage}>
      <img className={s.islands} src="/landing/v5/hero.webp" width={1600} height={1000}
        alt="Four small 3D scenes on coloured plinths: a classroom desk with a tablet, a clinic kiosk, a presenter's monitor with a camera, and a shop counter with a phone. Each screen shows a Remwa avatar talking, with captions." />
      {PROPS.map((p) => (
        <span key={p.name} className={s.prop} data-depth={p.depth} data-x={p.x}
          style={{ left: `${p.x}%`, top: `${p.y}%`, width: `${p.size}%`, rotate: `${p.rot}deg` }}>
          <img src={`/landing/v5/props/${p.name}.webp`} alt="" width={320} height={320} />
        </span>
      ))}
    </div>
  );
}
