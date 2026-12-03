"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { Icon, type IconName } from "../_landing/icons";
import s from "./app.module.css";

// Profile button in the workspace top bar. It opens a panel with who is signed in, their
// organisation and role, this month's live minutes, the two-step sign-in state (FR-AUTH-01)
// and the account links. Uses the native popover API: Escape and outside clicks close it.
type Props = { email: string; orgName: string | null; role: string | null; used: number; allowance: number; mfaOn: boolean };

const LINKS: { href: string; label: string; icon: IconName }[] = [
  { href: "/dashboard/security", label: "Account and security", icon: "lock" },
  { href: "/dashboard/usage", label: "Usage", icon: "card" },
  { href: "/dashboard/keys", label: "API keys", icon: "key" },
  { href: "/pricing", label: "Plans", icon: "up" },
];

const ROLE: Record<string, string> = { owner: "Owner", admin: "Admin", member: "Member" };

/** One or two letters from the address: "jane.doe@x" gives "JD", "aaron@x" gives "A". */
export function initials(email: string) {
  const parts = (email.split("@")[0] ?? "").split(/[._\-+]+/).map((p) => p.replace(/[^a-z]/gi, "")).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts[1]?.[0] ?? "")).toUpperCase();
}

export function ProfileMenu({ email, orgName, role, used, allowance, mfaOn }: Props) {
  const panel = useRef<HTMLDivElement>(null);
  const path = usePathname();
  // Close after navigating.
  useEffect(() => { panel.current?.hidePopover?.(); }, [path]);
  const pct = Math.min(100, Math.round((used / allowance) * 100));
  const who = initials(email);

  return (
    <>
      <button type="button" className={s.profileBtn} popoverTarget="profile-panel" aria-label={`Profile: ${email}`} title={email}>
        {who}
      </button>
      <div id="profile-panel" ref={panel} popover="auto" className={s.profile} role="dialog" aria-labelledby="profile-email">
        <div className={s.profileHead}>
          <span className={s.profileDisc} aria-hidden>{who}</span>
          <div className={s.profileWho}>
            <strong id="profile-email">{email}</strong>
            <span>{orgName ? `${ROLE[role ?? ""] ?? "Member"} of ${orgName}` : "No organisation yet"}</span>
          </div>
        </div>

        <div className={s.profileStats}>
          <div className={s.profileStat}>
            <span className={s.overline}>Live minutes</span>
            <strong>{used} <small>of {allowance}</small></strong>
            <span className={s.meter} aria-hidden><span style={{ width: `${pct}%` }} data-high={pct >= 80} /></span>
          </div>
          <a className={s.profileStat} href="/dashboard/security">
            <span className={s.overline}>Two-step sign-in</span>
            <strong className={s.profileMfa} data-on={mfaOn}>{mfaOn ? "On" : "Off"}</strong>
            <span className={s.muted}>{mfaOn ? "Authenticator app" : "Set it up"}</span>
          </a>
        </div>

        <nav className={s.profileLinks} aria-label="Account">
          {LINKS.map((l) => (
            <a key={l.href} href={l.href} aria-current={path === l.href ? "page" : undefined}>
              <Icon name={l.icon} size={18} />{l.label}
            </a>
          ))}
        </nav>

        <div className={s.profileFoot}>
          <form action="/auth/signout" method="post">
            <button type="submit" className={`${s.btn} ${s.sm} ${s.secondary}`}><Icon name="logout" size={16} />Sign out</button>
          </form>
          <form action="/auth/signout" method="post">
            <input type="hidden" name="scope" value="global" />
            <button type="submit" className={s.profileQuiet}>Sign out on all devices</button>
          </form>
        </div>
      </div>
    </>
  );
}
