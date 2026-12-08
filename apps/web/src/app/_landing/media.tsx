"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "./icons";
import s from "./landing.module.css";

const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// A muted loop that downloads nothing until it nears the screen, plays only while on screen, and
// never autoplays under reduced motion. The pause button covers WCAG 2.2.2 (moving content over 5 s).
export function LazyVideo({ name, label, poster, width, height, className = "" }: {
  name: string; label: string; poster: string; width: number; height: number; className?: string;
}) {
  const ref = useRef<HTMLVideoElement>(null);
  const [paused, setPaused] = useState(true);
  const userPaused = useRef(false);

  useEffect(() => {
    const v = ref.current!;
    if (reduced()) return;
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting && !userPaused.current) {
        if (v.preload !== "auto") { v.preload = "auto"; v.load(); }
        v.play().then(() => setPaused(false)).catch(() => {});
      } else if (!e.isIntersecting) { v.pause(); setPaused(true); }
    }, { rootMargin: "200px" });
    io.observe(v);
    return () => io.disconnect();
  }, []);

  const toggle = () => {
    const v = ref.current!;
    if (v.paused) {
      userPaused.current = false;
      if (v.preload !== "auto") { v.preload = "auto"; v.load(); }
      v.play().then(() => setPaused(false)).catch(() => {});
    } else { userPaused.current = true; v.pause(); setPaused(true); }
  };

  return (
    <div className={`${s.videoBox} ${className}`}>
      <video ref={ref} poster={poster} width={width} height={height} muted loop playsInline preload="none"
        aria-label={label}>
        <source src={`/landing/v6/${name}.webm`} type="video/webm" />
        <source src={`/landing/v6/${name}.mp4`} type="video/mp4" />
      </video>
      <button type="button" className={s.playToggle} onClick={toggle} aria-label={paused ? "Play video" : "Pause video"}>
        <Icon name={paused ? "play" : "pause"} size={16} />
      </button>
    </div>
  );
}

// One entrance per block: children rise in turn as the block enters. Content is visible by default;
// it is only hidden once script has run, the block is below the fold and motion is allowed.
export function Reveal({ children, className = "", as: Tag = "div" }: {
  children: ReactNode; className?: string; as?: "div" | "ol" | "ul";
}) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = ref.current!;
    if (reduced() || el.getBoundingClientRect().top < innerHeight * 0.9) return;
    el.dataset.reveal = "pre";
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) { el.dataset.reveal = "in"; io.disconnect(); }
    }, { rootMargin: "0px 0px -12% 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return <Tag ref={ref as never} className={`${s.reveal} ${className}`}>{children}</Tag>;
}
