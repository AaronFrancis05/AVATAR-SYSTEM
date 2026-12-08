"use client";

import { useEffect, useState } from "react";
import c from "./cookie-notice.module.css";

// Cookie notice and settings (Figma "Landing · first visit (cookie notice)" 40:99 and
// "Landing · cookie settings" 40:308).
// The notice only asks when there is something to ask about (Aaron, 2026-12-08: "I don't want it to
// always display"). Essential cookies (sign-in, language) need no consent under GDPR art. 6(1)(b),
// ePrivacy art. 5(3) or Uganda's DPPA, only the disclosure on /privacy#cookies. No analytics script is
// installed today, so the notice stays hidden; set NEXT_PUBLIC_ANALYTICS=on when one is, and it asks once.
// A choice is kept for 12 months, then asked again. Cookie settings in the footer opens it any time.
const ANALYTICS = process.env.NEXT_PUBLIC_ANALYTICS === "on";
const KEY = "cookie-choice";
const MAX_AGE_MS = 365 * 24 * 60 * 60 * 1000;
const OPEN = "cookie-settings:open";
type Choice = "essential" | "analytics";

function read(): Choice | null {
  try {
    const [v, at] = (window.localStorage.getItem(KEY) ?? "").split("|");
    if (at && Date.now() - Number(at) > MAX_AGE_MS) return null;
    return v === "essential" || v === "analytics" ? v : null;
  } catch {
    return null;
  }
}

function save(choice: Choice) {
  try {
    window.localStorage.setItem(KEY, `${choice}|${Date.now()}`);
  } catch {
    // private mode: the notice simply returns next visit
  }
}

export function CookieNotice() {
  const [view, setView] = useState<"hidden" | "notice" | "settings">("hidden");
  const [analytics, setAnalytics] = useState(false);

  useEffect(() => {
    const choice = read();
    setAnalytics(choice === "analytics");
    if (!choice && ANALYTICS) setView("notice");
    const open = () => {
      setAnalytics(read() === "analytics");
      setView("settings");
    };
    window.addEventListener(OPEN, open);
    return () => window.removeEventListener(OPEN, open);
  }, []);

  if (view === "hidden") return null;
  const choose = (choice: Choice) => {
    save(choice);
    setView("hidden");
  };

  return (
    <section className={c.box} role="region" aria-labelledby="cookie-title">
      {view === "notice" ? (
        <>
          <p id="cookie-title" className={c.text}>
            May we count which pages help people? No advertising cookies, ever.{" "}
            <button type="button" className={c.link} onClick={() => setView("settings")}>Details</button>
          </p>
          <div className={c.actions}>
            <button type="button" className={c.quiet} onClick={() => choose("essential")}>No thanks</button>
            <button type="button" className={c.main} onClick={() => choose("analytics")}>Allow</button>
          </div>
        </>
      ) : (
        <>
          <h2 id="cookie-title" className={c.title}>Choose cookies</h2>
          <p className={c.text}>You can change this any time from Cookie settings at the bottom of every page. <a href="/privacy#cookies">Privacy policy</a></p>
          <div className={c.option}>
            <div>
              <strong>Essential</strong>
              <p className={c.text}>Sign-in, security and your language choice. The site does not work without these.</p>
            </div>
            <input type="checkbox" checked disabled aria-label="Essential cookies, always on" />
          </div>
          <div className={c.option}>
            <label htmlFor="cookie-analytics">
              <strong>Analytics</strong>
              <span className={c.text}>{ANALYTICS
                ? "Which pages help people. We don't use any advertising or tracking cookies."
                : "Not in use: the site runs no analytics today."}</span>
            </label>
            <input id="cookie-analytics" type="checkbox" checked={analytics} disabled={!ANALYTICS}
              onChange={(e) => setAnalytics(e.target.checked)} />
          </div>
          <div className={c.actions}>
            <button type="button" className={c.quiet} onClick={() => choose("essential")}>Only essential</button>
            <button type="button" className={c.main} onClick={() => choose(analytics ? "analytics" : "essential")}>Save choices</button>
          </div>
        </>
      )}
    </section>
  );
}

export function CookieSettingsLink({ className }: { className?: string }) {
  return (
    <button type="button" className={className} onClick={() => window.dispatchEvent(new Event(OPEN))}>
      Cookie settings
    </button>
  );
}
