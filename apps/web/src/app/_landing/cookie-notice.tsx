"use client";

import { useEffect, useState } from "react";
import c from "./cookie-notice.module.css";

// Cookie notice and settings (Figma "Landing · first visit (cookie notice)" 40:99 and
// "Landing · cookie settings" 40:308). Essential cookies only today: no analytics script is
// installed, so "Allow analytics" is stored for when one is, and nothing loads either way.
const KEY = "cookie-choice";
const OPEN = "cookie-settings:open";
type Choice = "essential" | "analytics";

function read(): Choice | null {
  try {
    const v = window.localStorage.getItem(KEY);
    return v === "essential" || v === "analytics" ? v : null;
  } catch {
    return null;
  }
}

function save(choice: Choice) {
  try {
    window.localStorage.setItem(KEY, choice);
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
    if (!choice) setView("notice");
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
          <h2 id="cookie-title" className={c.title}>Cookies on Avatar Platform</h2>
          <p className={c.text}>
            We use essential cookies to keep you signed in and remember your language. With your OK we also count
            which pages help people. We never use advertising cookies. <a href="/privacy#cookies">Privacy policy</a>
          </p>
          <div className={c.actions}>
            <button type="button" className={c.quiet} onClick={() => choose("essential")}>Only essential</button>
            <button type="button" className={c.quiet} onClick={() => setView("settings")}>Choose cookies</button>
            <button type="button" className={c.main} onClick={() => choose("analytics")}>Allow analytics</button>
          </div>
        </>
      ) : (
        <>
          <h2 id="cookie-title" className={c.title}>Choose cookies</h2>
          <p className={c.text}>You can change this any time from Cookie settings at the bottom of every page.</p>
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
              <span className={c.text}>Which pages help people. We don&apos;t use any advertising or tracking cookies.</span>
            </label>
            <input id="cookie-analytics" type="checkbox" checked={analytics} onChange={(e) => setAnalytics(e.target.checked)} />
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
