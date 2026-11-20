import type { ReactNode } from "react";
import { membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import { liveMinutesThisMonth } from "@/server/workspace";
import s from "../_app/app.module.css";
import { Rail } from "../_app/rail";
import { Icon } from "../_landing/icons";

// Workspace shell (Figma "v4 · App workspace", node 111:37): icon rail, top bar with the
// organisation and this month's pilot allowance. Pilot plan: 30 live and 5 video minutes.
export default async function DashboardLayout({ children }: { children: ReactNode }) {
  // The shell only; each page and action calls requireUser() itself, which enforces MFA for owners.
  const { user, who } = await requireUser({ mfaSetup: true });
  const m = await membership(user, who.id);
  const used = m ? await liveMinutesThisMonth(user, m.orgId) : 0;
  return (
    <div className={`${s.root} ${s.shell}`}>
      <Rail />
      <div className={s.main}>
        <header className={s.topbar}>
          <span className={s.pill}>{m ? `${m.orgName} · Pilot` : "No organisation yet"}</span>
          <div className={s.pills} data-tour="usage">
            <span className={s.pill} title="Live minutes used this month"><Icon name="mic" size={16} />Live {used} / 30 min</span>
            <a className={`${s.btn} ${s.sm} ${s.secondary}`} href="/pricing">See plans</a>
            <span className={s.muted} style={{ fontSize: "0.875rem" }}>{who.email}</span>
          </div>
        </header>
        {children}
      </div>
    </div>
  );
}
