"use client";

import type { ReactNode } from "react";
import { useSessionView } from "../_auth/session-sync";

// Signed-in awareness for the public pages (FR-AUTH-01). The pages are static, so they render
// the signed-out buttons first and swap them once the session check answers (see
// app/_auth/session-sync.tsx, which also keeps them in step with other tabs). If the check fails
// the signed-out buttons stay: they still work, because /login and /signup send a signed-in
// visitor on to the dashboard.

type Classes = { ghost: string; primary: string };

/** Header buttons: Sign in and Join the pilot, or the way back in for a signed-in visitor. */
export function AccountActions({ cls, children }: { cls: Classes; children: ReactNode }) {
  const v = useSessionView();
  if (!("href" in v)) return <>{children}</>;
  return (
    <>
      <form action="/auth/signout" method="post" style={{ display: "contents" }}>
        <button type="submit" className={cls.ghost}>Sign out</button>
      </form>
      <a className={cls.primary} href={v.href}>{v.label}</a>
    </>
  );
}

/** A "Start free" button that becomes "Open your dashboard" (or the step left) once signed in. */
export function StartLink({ className, children }: { className: string; children: ReactNode }) {
  const v = useSessionView();
  if (!("href" in v)) return <a className={className} href="/start">{children}</a>;
  return <a className={className} href={v.href}>{v.state === "signed_in" ? "Open your dashboard" : v.label}</a>;
}
