"use client";

import { useEffect, useSyncExternalStore } from "react";
import type { SessionView } from "@/server/auth-policy";

// Keeps every open page in step with the session (FR-AUTH-01). The session cookies are HttpOnly,
// so pages learn who is signed in from /auth/session, never from a script reading tokens.
//
// - Tabs in one browser: after each check a page writes the session's opaque tag to localStorage.
//   The browser sends a `storage` event to the other tabs only when that value changes, so a
//   sign-in, sign-out or account switch in one tab makes the others check again. They ask the
//   server rather than trust the message.
// - Other browsers and devices (sign out everywhere, a password reset): signed-in pages check every
//   minute while visible, and when the tab comes back into view or the connection returns.
// - A failed check (offline, Supabase down) never changes what a page shows.

const KEY = "remwa.session";
const RECHECK_MS = 30_000;
const POLL_MS = 60_000;

let view: SessionView = { state: "unknown" };
let checkedAt = 0;
let inflight: Promise<void> | null = null;
let wired = false;
const listeners = new Set<() => void>();

const tag = (v: SessionView) => ("acct" in v ? `${v.state}:${v.acct}` : v.state);

function announce(v: SessionView) {
  try {
    if (localStorage.getItem(KEY) !== tag(v)) localStorage.setItem(KEY, tag(v));
  } catch {
    // Storage blocked (private mode, policy): the minute checks still keep this tab right.
  }
}

/** Asks the server who is signed in. `force` skips the 30-second reuse of the last answer. */
export function checkSession(force = false) {
  if (inflight || (!force && Date.now() - checkedAt < RECHECK_MS)) return;
  inflight = fetch("/auth/session", { cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(6000) })
    .then((r) => (r.ok ? (r.json() as Promise<SessionView>) : null))
    .catch(() => null)
    .then((next) => {
      checkedAt = Date.now();
      if (!next || next.state === "unknown") return;
      announce(next);
      if (tag(next) !== tag(view)) {
        view = next;
        listeners.forEach((l) => l());
      }
    })
    .finally(() => { inflight = null; });
}

function wire() {
  if (wired) return;
  wired = true;
  window.addEventListener("storage", (e) => { if (e.key === KEY || e.key === null) checkSession(true); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") checkSession(); });
  window.addEventListener("pageshow", (e) => { if (e.persisted) checkSession(true); });
  window.addEventListener("online", () => checkSession(true));
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

const unknown: SessionView = { state: "unknown" };

/** The visitor's session as last checked; `unknown` on the server and until the first answer. */
export function useSessionView(): SessionView {
  useEffect(() => {
    wire();
    checkSession();
  }, []);
  return useSyncExternalStore(subscribe, () => view, () => unknown);
}

/** On every page (root layout): takes part in the sync even where nothing shows the session. */
export function SessionSync() {
  useSessionView();
  return null;
}

/**
 * On pages rendered for one account (dashboard, welcome). Nothing stays on screen for an account
 * that left. Signed out in another tab or browser: the page goes to sign-in, which says why and
 * brings the visitor back here afterwards; `replace` keeps the stale page out of Back. Another
 * account signed in: the page reloads, and the server's own checks send it to MFA or the right
 * workspace.
 */
export function SessionGuard({ acct }: { acct: string }) {
  const v = useSessionView();
  useEffect(() => {
    const t = setInterval(() => { if (document.visibilityState === "visible") checkSession(true); }, POLL_MS);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    if (v.state === "unknown") return;
    if (v.state === "signed_out") {
      const here = window.location.pathname + window.location.search;
      window.location.replace(`/login?signed_out=elsewhere&next=${encodeURIComponent(here)}`);
    } else if ("acct" in v && v.acct !== acct) {
      window.location.reload();
    }
  }, [v, acct]);
  return null;
}
