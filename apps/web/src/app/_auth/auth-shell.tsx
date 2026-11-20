import type { ReactNode } from "react";
import s from "../_app/app.module.css";
import { LogoMark } from "../_landing/icons";
import a from "./auth.module.css";

// The sign-in screens' frame: the onboarding split layout, form on the left and a tinted panel of
// studio props on the right (hidden under 900 px, so the form comes first on phones). Decorative only.
const ART = {
  sky: [["shield", 12, 18, 11, -8], ["chat-bubble", 56, 34, 9.5, 8], ["mic", 18, 58, 9, 6]],
  sage: [["link", 14, 16, 10, -6], ["shield", 54, 40, 11, 6], ["star", 18, 64, 6, -10]],
  sand: [["file-text", 12, 18, 10, -8], ["computer", 50, 42, 12, 6], ["bulb", 20, 64, 7.5, -4]],
} as const;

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
        <div className={s.artNote}>
          <p><strong>{note[0]}</strong></p>
          <p className={s.muted} style={{ fontSize: "0.875rem" }}>{note[1]}</p>
        </div>
        {ART[tint].map(([prop, l, t, w, r]) => (
          <img key={prop} className={`${s.prop} ${s.float}`} src={`/landing/v5/props/${prop}.webp`} alt="" width={320}
            height={320} style={{ left: `${l}%`, top: `${t}%`, width: `${w}rem`, rotate: `${r}deg` }} />
        ))}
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
