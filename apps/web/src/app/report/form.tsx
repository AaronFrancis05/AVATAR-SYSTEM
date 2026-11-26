"use client";

import { useActionState } from "react";
import { reportAction, type ReportState } from "./actions";

type Options = Record<string, string>;

export function ReportForm({ categories, targets }: { categories: Options; targets: Options }) {
  const [state, action, pending] = useActionState<ReportState, FormData>(reportAction, {});
  if (state.done) {
    return (
      <div role="status">
        <h2>Thank you. We have your report.</h2>
        <p>We review every report and act within 48 hours. If it breaks our rules we take the avatar, video or call
          down. If you gave an email address, we write back when it is done.</p>
      </div>
    );
  }
  return (
    <form action={action} className="stack">
      <label htmlFor="target_type">What are you reporting?</label>
      <select id="target_type" name="target_type" defaultValue="persona" required>
        {Object.entries(targets).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>

      <label htmlFor="target_ref">Where did you see it?</label>
      <input id="target_ref" name="target_ref" required maxLength={500}
        placeholder="A link, an ID, or the name of the website or app" />

      <label htmlFor="category">What is wrong?</label>
      <select id="category" name="category" defaultValue="" required>
        <option value="" disabled>Choose one</option>
        {Object.entries(categories).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>

      <label htmlFor="description">What happened?</label>
      <textarea id="description" name="description" required minLength={10} maxLength={4000} rows={5}
        placeholder="What did the avatar say or show, and when?" />

      <label htmlFor="reporter_email">Your email (optional)</label>
      <input id="reporter_email" name="reporter_email" type="email" maxLength={320} autoComplete="email"
        aria-describedby="email-note" />
      <p id="email-note" className="lede" style={{ margin: 0, fontSize: "0.875rem" }}>
        Only so we can tell you what we did. We do not share it with the company behind the avatar.
      </p>

      {/* Left empty by people; bots that fill every field are dropped. */}
      <div aria-hidden="true" style={{ position: "absolute", left: "-10000px", width: 1, height: 1, overflow: "hidden" }}>
        <label htmlFor="website">Website</label>
        <input id="website" name="website" tabIndex={-1} autoComplete="off" />
      </div>

      {state.error && <p className="error" role="alert">{state.error}</p>}
      <button type="submit" disabled={pending}>{pending ? "Sending…" : "Send report"}</button>
    </form>
  );
}
