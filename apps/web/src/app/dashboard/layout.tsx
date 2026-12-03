import type { ReactNode } from "react";
import { accountTag } from "@/server/auth-policy";
import { membership } from "@/server/dashboard";
import { env } from "@/server/env";
import { requireUser } from "@/server/session";
import { NOINDEX } from "@/server/seo";
import { liveMinutesThisMonth } from "@/server/workspace";
import s from "../_app/app.module.css";
import { SessionGuard } from "../_auth/session-sync";
import { ProfileMenu } from "../_app/profile-menu";
import { Rail } from "../_app/rail";
import { Icon, LogoMark } from "../_landing/icons";

// Signed-in workspace: never in search results (robots.ts also keeps crawlers out).
export const metadata = { robots: NOINDEX };

// Workspace shell (Figma "v4 · App workspace", node 111:37): icon rail, top bar with the
// organisation and this month's pilot allowance. Pilot plan: 30 live and 5 video minutes.
export default async function DashboardLayout({ children }: { children: ReactNode }) {
  // The shell only; each page and action calls requireUser() itself, which enforces MFA for owners.
  const { user, who, mfa } = await requireUser({ mfaSetup: true });
  const m = await membership(user, who.id);
  const used = m ? await liveMinutesThisMonth(user, m.orgId) : 0;
  return (
    <div className={`${s.root} ${s.shell}`}>
      <SessionGuard acct={accountTag(env.supabaseSecretKey, who.id)} />
      <Rail email={who.email ?? ""} />
      <div className={s.main}>
        <header className={s.topbar}>
          <span className={`${s.pill} ${s.org}`}>
            <a href="/" className={s.topLogo} aria-label="Remwa Avatars home"><LogoMark size={22} /></a>
            <span className={s.orgName}>{m ? m.orgName : "No organisation yet"}</span>
          </span>
          <div className={s.pills} data-tour="usage">
            <span className={s.pill} title="Live minutes used this month"><Icon name="mic" size={16} /><span className={s.wideOnly}>Live&nbsp;</span>{used} / 30 min</span>
            <a className={`${s.btn} ${s.sm} ${s.secondary} ${s.wideOnly}`} href="/pricing">See plans</a>
            <ProfileMenu email={who.email ?? ""} orgName={m?.orgName ?? null} role={m?.role ?? null}
              used={used} allowance={30} mfaOn={mfa.hasFactor} />
          </div>
        </header>
        {children}
      </div>
    </div>
  );
}
