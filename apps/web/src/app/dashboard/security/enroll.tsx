"use client";

import { useActionState, useState, useTransition } from "react";
import s from "../../_app/app.module.css";
import a from "../../_auth/auth.module.css";
import { confirmEnroll, type ConfirmState, type Started, startEnroll } from "./actions";

export function Enroll({ next }: { next?: string }) {
  const [started, setStarted] = useState<Started | null>(null);
  const [starting, start] = useTransition();
  const [state, action, pending] = useActionState<ConfirmState, FormData>(confirmEnroll, {});

  if (state.done) {
    return (
      <div className={a.section}>
        <p className={s.notice} role="status">Authenticator app set up. You will be asked for a code each time you sign in.</p>
        {next && <a className={`${s.btn} ${s.primary}`} href={next} style={{ justifySelf: "start" }}>Continue</a>}
      </div>
    );
  }
  if (!started?.factorId) {
    return (
      <div className={a.actions}>
        <button type="button" className={`${s.btn} ${s.primary}`} disabled={starting}
          onClick={() => start(async () => setStarted(await startEnroll()))}>{starting ? "Starting…" : "Set up authenticator app"}</button>
        {started?.error && <p className={s.error} role="alert">{started.error}</p>}
      </div>
    );
  }
  return (
    <form action={action} className={a.section}>
      <input type="hidden" name="factorId" value={started.factorId} />
      <ol style={{ margin: 0, paddingLeft: "1.25rem", display: "grid", gap: "0.375rem" }}>
        <li>Open an authenticator app, for example Google Authenticator, Microsoft Authenticator or 1Password.</li>
        <li>Scan this code, or type the setup key.</li>
        <li>Enter the 6-digit code the app shows.</li>
      </ol>
      <div className={a.qr}>
        {/* Supabase returns the QR code as an SVG data URL. */}
        <img src={started.qr} alt="QR code that adds Remwa Avatars to your authenticator app" />
        <div className={s.field}>
          <span className={a.hint}>Setup key</span>
          <code className={a.secret}>{started.secret}</code>
        </div>
      </div>
      <div className={s.field}>
        <label htmlFor="code">6-digit code</label>
        <input id="code" name="code" className={`${s.input} ${a.code}`} inputMode="numeric" autoComplete="one-time-code"
          pattern="[0-9 ]*" maxLength={7} required style={{ maxWidth: "14rem" }} />
      </div>
      {state.error && <p className={s.error} role="alert">{state.error}</p>}
      <div className={a.actions}>
        <button type="submit" className={`${s.btn} ${s.primary}`} disabled={pending}>{pending ? "Checking…" : "Turn on"}</button>
      </div>
    </form>
  );
}
