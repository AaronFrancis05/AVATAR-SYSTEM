"use client";

import { useActionState } from "react";
import { type LinkState, sendSignInLink } from "./actions";

export function LoginForm() {
  const [state, action, pending] = useActionState<LinkState, FormData>(sendSignInLink, {});
  if (state.sent) {
    return (
      <p className="notice" role="status">
        Link sent to <strong>{state.sent}</strong>. Open it on this device. It works once and expires in an hour.
      </p>
    );
  }
  return (
    <form action={action} className="stack">
      <label htmlFor="email">Email address</label>
      <input id="email" name="email" type="email" autoComplete="email" required />
      {state.error && <p className="error" role="alert">{state.error}</p>}
      <button type="submit" disabled={pending}>{pending ? "Sending…" : "Email me a sign-in link"}</button>
    </form>
  );
}
