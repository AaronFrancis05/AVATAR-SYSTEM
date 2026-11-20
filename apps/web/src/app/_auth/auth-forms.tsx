"use client";

import { useActionState, useEffect, useId, useState } from "react";
import {
  type AuthState, requestPasswordReset, sendSignInLink, setNewPassword, signInWithPassword, signInWithProvider, signUp,
  verifyMfa,
} from "../login/actions";
import s from "../_app/app.module.css";
import a from "./auth.module.css";

const MIN = 12;

function Problem({ state, id }: { state: AuthState; id: string }) {
  return state.error ? <p id={id} className={s.error} role="alert">{state.error}</p> : null;
}

function Sent({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <div className={a.fields} role="status">
      <p className={s.notice}>{children} <strong>{to}</strong>.</p>
      <p className={a.hint}>Open it on this device. It works once and expires in an hour. Nothing there? Check spam, then try again.</p>
    </div>
  );
}

// Controlled, so React's reset after a form action does not wipe what was typed. Passwords are
// left uncontrolled on purpose: they clear after a failed attempt.
function EmailField({ state, errId, autoFocus }: { state: AuthState; errId: string; autoFocus?: boolean }) {
  const [value, setValue] = useState("");
  return (
    <div className={s.field}>
      <label htmlFor="email">Email address</label>
      <input id="email" name="email" type="email" className={s.input} autoComplete="username" inputMode="email"
        required maxLength={254} autoFocus={autoFocus} value={value} onChange={(e) => setValue(e.target.value)}
        aria-invalid={state.field === "email" || undefined} aria-describedby={state.field === "email" ? errId : undefined} />
    </div>
  );
}

function PasswordField({ state, errId, isNew, label = "Password", extra }: {
  state: AuthState; errId: string; isNew?: boolean; label?: string; extra?: React.ReactNode;
}) {
  const [shown, setShown] = useState(false);
  const [len, setLen] = useState(0);
  const hintId = useId();
  useEffect(() => setLen(0), [state]); // the form clears the password after each attempt
  const described = [isNew ? hintId : null, state.field === "password" ? errId : null].filter(Boolean).join(" ");
  return (
    <div className={s.field}>
      <div className={a.labelRow}><label htmlFor="password">{label}</label>{extra}</div>
      <div className={a.password}>
        <input id="password" name="password" type={shown ? "text" : "password"} className={s.input} required
          autoComplete={isNew ? "new-password" : "current-password"} minLength={isNew ? MIN : undefined} maxLength={72}
          onChange={(e) => setLen(e.target.value.length)}
          aria-invalid={state.field === "password" || undefined} aria-describedby={described || undefined} />
        <button type="button" className={a.reveal} onClick={() => setShown(!shown)} aria-pressed={shown}
          aria-controls="password">{shown ? "Hide" : "Show"}</button>
      </div>
      {isNew && (
        <p id={hintId} className={a.hint} data-ok={len >= MIN}>
          {len >= MIN ? "Long enough. " : `At least ${MIN} characters. `}
          A short sentence you will remember works well. We check it against known breached passwords.
        </p>
      )}
    </div>
  );
}

const GOOGLE = (
  <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
    <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
    <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
    <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
    <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
  </svg>
);
const GITHUB = (
  <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="currentColor">
    <path d="M12 .3a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2.2c-3.3.7-4-1.4-4-1.4-.6-1.4-1.4-1.8-1.4-1.8-1.1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1.1 1.8 2.8 1.3 3.5 1 .1-.8.4-1.3.8-1.6-2.7-.3-5.5-1.3-5.5-5.9 0-1.3.5-2.4 1.2-3.2-.1-.3-.5-1.5.1-3.2 0 0 1-.3 3.3 1.2a11.5 11.5 0 0 1 6 0C17.3 4.7 18.3 5 18.3 5c.7 1.7.2 2.9.1 3.2.8.8 1.2 1.9 1.2 3.2 0 4.6-2.8 5.6-5.5 5.9.4.4.8 1.1.8 2.2v3.3c0 .3.2.7.8.6A12 12 0 0 0 12 .3" />
  </svg>
);

export function ProviderButtons({ providers, next, verb }: { providers: string[]; next?: string; verb: string }) {
  if (providers.length === 0) return null;
  return (
    <>
      <form action={signInWithProvider} className={a.providers}>
        <input type="hidden" name="next" value={next ?? ""} />
        {providers.includes("google") && (
          <button type="submit" name="provider" value="google" className={`${s.btn} ${a.provider}`}>{GOOGLE}{verb} with Google</button>
        )}
        {providers.includes("github") && (
          <button type="submit" name="provider" value="github" className={`${s.btn} ${a.provider}`}>{GITHUB}{verb} with GitHub</button>
        )}
      </form>
      <div className={a.divider}>or with email</div>
    </>
  );
}

export function SignInForm({ next }: { next?: string }) {
  const [mode, setMode] = useState<"password" | "link">("password");
  const [pw, pwAction, pwPending] = useActionState<AuthState, FormData>(signInWithPassword, {});
  const [link, linkAction, linkPending] = useActionState<AuthState, FormData>(sendSignInLink, {});
  const errId = useId();
  if (link.sent) return <Sent to={link.sent}>If there is an account, we sent a sign-in link to</Sent>;
  const state = mode === "password" ? pw : link;
  return (
    <form action={mode === "password" ? pwAction : linkAction} className={a.fields} noValidate>
      <input type="hidden" name="next" value={next ?? ""} />
      <EmailField state={state} errId={errId} />
      {mode === "password" && (
        <PasswordField state={state} errId={errId} extra={<a href="/forgot-password">Forgot password?</a>} />
      )}
      <Problem state={state} id={errId} />
      {mode === "password" ? (
        <>
          <button type="submit" className={`${s.btn} ${s.primary} ${s.wide}`} disabled={pwPending}>{pwPending ? "Signing in…" : "Sign in"}</button>
          <button type="button" className={`${s.btn} ${s.ghost} ${s.wide}`} onClick={() => setMode("link")}>Email me a sign-in link instead</button>
        </>
      ) : (
        <>
          <button type="submit" className={`${s.btn} ${s.primary} ${s.wide}`} disabled={linkPending}>{linkPending ? "Sending…" : "Email me a sign-in link"}</button>
          <button type="button" className={`${s.btn} ${s.ghost} ${s.wide}`} onClick={() => setMode("password")}>Use my password</button>
        </>
      )}
    </form>
  );
}

export function SignUpForm() {
  const [state, action, pending] = useActionState<AuthState, FormData>(signUp, {});
  const errId = useId();
  if (state.sent) return <Sent to={state.sent}>Almost there. To confirm your address, open the link we sent to</Sent>;
  return (
    <form action={action} className={a.fields} noValidate>
      <EmailField state={state} errId={errId} />
      <PasswordField state={state} errId={errId} isNew />
      <label className={a.check}>
        <input type="checkbox" name="adult" value="yes" required defaultChecked={state.adult}
          key={String(state.adult)} />
        <span>I am 18 or older.</span>
      </label>
      <Problem state={state} id={errId} />
      <button type="submit" className={`${s.btn} ${s.primary} ${s.wide}`} disabled={pending}>{pending ? "Creating account…" : "Create account"}</button>
    </form>
  );
}

export function ForgotForm() {
  const [state, action, pending] = useActionState<AuthState, FormData>(requestPasswordReset, {});
  const errId = useId();
  if (state.sent) return <Sent to={state.sent}>If there is an account, we sent a reset link to</Sent>;
  return (
    <form action={action} className={a.fields} noValidate>
      <EmailField state={state} errId={errId} autoFocus />
      <Problem state={state} id={errId} />
      <button type="submit" className={`${s.btn} ${s.primary} ${s.wide}`} disabled={pending}>{pending ? "Sending…" : "Send reset link"}</button>
    </form>
  );
}

export function NewPasswordForm({ email, submit = "Save new password" }: { email?: string; submit?: string }) {
  const [state, action, pending] = useActionState<AuthState, FormData>(setNewPassword, {});
  const errId = useId();
  return (
    <form action={action} className={a.fields} noValidate>
      {/* Lets password managers save the new password against the right account. */}
      <input type="email" name="username" autoComplete="username" defaultValue={email} hidden readOnly />
      <PasswordField state={state} errId={errId} isNew label="New password" />
      <Problem state={state} id={errId} />
      <button type="submit" className={`${s.btn} ${s.primary} ${s.wide}`} disabled={pending}>{pending ? "Saving…" : submit}</button>
    </form>
  );
}

export function MfaForm({ next }: { next?: string }) {
  const [state, action, pending] = useActionState<AuthState, FormData>(verifyMfa, {});
  const errId = useId();
  return (
    <form action={action} className={a.fields} noValidate>
      <input type="hidden" name="next" value={next ?? ""} />
      <div className={s.field}>
        <label htmlFor="code">6-digit code</label>
        <input id="code" name="code" className={`${s.input} ${a.code}`} inputMode="numeric" autoComplete="one-time-code"
          pattern="[0-9 ]*" maxLength={7} required autoFocus
          aria-invalid={state.field === "code" || undefined} aria-describedby={state.error ? errId : undefined} />
      </div>
      <Problem state={state} id={errId} />
      <button type="submit" className={`${s.btn} ${s.primary} ${s.wide}`} disabled={pending}>{pending ? "Checking…" : "Verify"}</button>
    </form>
  );
}
