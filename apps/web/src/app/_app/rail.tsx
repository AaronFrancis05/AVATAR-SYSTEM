"use client";

import { usePathname } from "next/navigation";
import { Icon, type IconName, LogoMark } from "../_landing/icons";
import s from "./app.module.css";

// The workspace's icon rail (Figma 111:37). Only pages that exist are listed: sessions, videos
// and usage get their own screens later, so they are not shown as dead links here.
const ITEMS: { href: string; label: string; icon: IconName }[] = [
  { href: "/dashboard", label: "Home", icon: "home" },
  { href: "/dashboard/avatars", label: "Avatars", icon: "persona" },
  { href: "/dashboard/setup", label: "New", icon: "plus" },
  { href: "/dashboard/keys", label: "API keys", icon: "key" },
  { href: "/dashboard/security", label: "Security", icon: "lock" },
  { href: "/api/v1/openapi.json", label: "API docs", icon: "code" },
];

export function Rail() {
  const path = usePathname();
  return (
    <nav className={s.rail} aria-label="Workspace">
      <a className={s.railLogo} href="/" aria-label="Remwa Avatars home"><LogoMark size={32} /></a>
      {ITEMS.map((it) => (
        <a key={it.href} href={it.href} className={s.railItem} data-tour={it.href === "/dashboard/avatars" ? "avatars" : undefined}
          aria-current={path === it.href ? "page" : undefined}>
          <Icon name={it.icon} size={22} />
          {it.label}
        </a>
      ))}
      <span className={s.railSpacer} />
      <form action="/auth/signout" method="post" className={s.railForm}>
        <button type="submit" className={s.railButton}><Icon name="logout" size={22} />Sign out</button>
      </form>
    </nav>
  );
}
