"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { Icon, type IconName, LogoMark } from "../_landing/icons";
import s from "./app.module.css";

// The workspace's icon rail (Figma 111:37). Only pages that exist are listed: sessions, videos
// and usage get their own screens later, so they are not shown as dead links here.
// On phones the rail becomes a bottom bar with five slots; items marked `more` move into the
// "More" sheet so labels never wrap.
const ITEMS: { href: string; label: string; icon: IconName; more?: true }[] = [
  { href: "/dashboard", label: "Home", icon: "home" },
  { href: "/dashboard/avatars", label: "Avatars", icon: "persona" },
  { href: "/dashboard/setup", label: "New", icon: "plus" },
  { href: "/dashboard/keys", label: "API keys", icon: "key" },
  { href: "/dashboard/usage", label: "Usage", icon: "card", more: true },
  { href: "/dashboard/security", label: "Security", icon: "lock", more: true },
  { href: "/docs/api", label: "API docs", icon: "code", more: true },
];

export function Rail({ email }: { email: string }) {
  const path = usePathname();
  const more = useRef<HTMLDetailsElement>(null);
  // Close the More sheet after navigating or on Escape.
  useEffect(() => { if (more.current) more.current.open = false; }, [path]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && more.current?.open) more.current.open = false; };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const inMore = ITEMS.some((it) => it.more && it.href === path);

  return (
    <nav className={s.rail} aria-label="Workspace" data-bottom-nav>
      <a className={s.railLogo} href="/" aria-label="Remwa Avatars home"><LogoMark size={32} /></a>
      {ITEMS.map((it) => (
        <a key={it.href} href={it.href} className={`${s.railItem} ${it.more ? s.railDesktop : ""} ${it.icon === "plus" ? s.railNew : ""}`}
          data-tour={it.href === "/dashboard/avatars" ? "avatars" : undefined}
          aria-current={path === it.href ? "page" : undefined}>
          <span className={s.railIcon}><Icon name={it.icon} size={22} /></span>
          <span className={s.railLabel}>{it.label}</span>
        </a>
      ))}
      <span className={s.railSpacer} />
      <form action="/auth/signout" method="post" className={`${s.railForm} ${s.railDesktop}`}>
        <button type="submit" className={s.railButton}><span className={s.railIcon}><Icon name="logout" size={22} /></span>Sign out</button>
      </form>

      <details ref={more} className={s.more}>
        <summary className={s.railItem} aria-current={inMore ? "page" : undefined}>
          <span className={s.railIcon}><Icon name="more" size={22} /></span>
          <span className={s.railLabel}>More</span>
        </summary>
        <div className={s.sheet}>
          <p className={s.sheetWho}>{email}</p>
          {ITEMS.filter((it) => it.more).map((it) => (
            <a key={it.href} href={it.href} className={s.sheetItem} aria-current={path === it.href ? "page" : undefined}>
              <Icon name={it.icon} size={20} />{it.label}
            </a>
          ))}
          <a href="/pricing" className={s.sheetItem}><Icon name="card" size={20} />Plans</a>
          <form action="/auth/signout" method="post" style={{ margin: 0 }}>
            <button type="submit" className={s.sheetItem}><Icon name="logout" size={20} />Sign out</button>
          </form>
        </div>
      </details>
    </nav>
  );
}
