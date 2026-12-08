import type { ReactNode } from "react";
import s from "../_app/app.module.css";
import { LogoMark } from "../_landing/icons";
import a from "./auth.module.css";

// The sign-in screens' frame: the onboarding split layout, form on the left and a photograph on the right
// (hidden under 900 px, so the form comes first on phones). Decorative only. Photos: landing v6, CC0 or
// public domain (LICENSES.yaml LANDING-PHOTOS); the clay props went with the 2026-12-08 review.
const ART = { sky: "classroom", sage: "clinic", sand: "market" } as const;

export type Tint = keyof typeof ART;

export function AuthShell({ children, tint = "sky", note }: {
  children: ReactNode; tint?: Tint; note: [string, string];
}) {
  return (
    <div className={`${s.root} ${s.split}`}>
      <main className={s.form}>
        <div className={s.formTop}>
          <a className={s.brand} href="/"><LogoMark size={28} />Remwa Avatars</a>
        </div>
        <div className={a.body}>{children}</div>
      </main>
      <div className={`${s.art} ${s[tint]} ${a.artHide}`} aria-hidden="true">
        <img className={s.artPhoto} src={`/landing/v6/${ART[tint]}-1600.webp`} srcSet={`/landing/v6/${ART[tint]}-800.webp 800w, /landing/v6/${ART[tint]}-1600.webp 1600w`} sizes="50vw" alt="" width={1600} height={1066} />
        <div className={s.artNote}>
          <p><strong>{note[0]}</strong></p>
          <p className={s.muted} style={{ fontSize: "0.875rem" }}>{note[1]}</p>
        </div>
      </div>
    </div>
  );
}

/** Privacy notice at the point of collection (GDPR art. 13, Uganda DPPA s. 13). */
export function AuthLegal({ signup = false }: { signup?: boolean }) {
  return (
    <p className={a.legal}>
      {signup ? "We use your email to run your account and nothing else. " : ""}
      Accounts are for people 18 or older. See how we handle your data in our{" "}
      <a href="/privacy" target="_blank" rel="noopener">privacy policy</a>.
    </p>
  );
}
