"use client";

import { useActionState, useState } from "react";
import {
  createKeyAction, createOrganisationAction, type FormState, revokeKeyAction, rotateKeyAction,
} from "./actions";

/** The one time a key exists in clear. Nothing on this page stores it. */
function NewKey({ state }: { state: FormState }) {
  const [copied, setCopied] = useState(false);
  if (!state.key) return null;
  return (
    <div className="reveal" role="status">
      <p><strong>Copy this key now.</strong> It is shown once and cannot be recovered. Keep it on your server.</p>
      <code className="key">{state.key}</code>
      <button type="button" onClick={() => navigator.clipboard.writeText(state.key!).then(() => setCopied(true))}>
        {copied ? "Copied" : "Copy key"}
      </button>
    </div>
  );
}

export function CreateOrganisationForm() {
  const [state, action, pending] = useActionState<FormState, FormData>(createOrganisationAction, {});
  return (
    <form action={action} className="stack">
      <label htmlFor="org-name">Organisation name</label>
      <input id="org-name" name="name" required maxLength={200} placeholder="Kampala Learning Centre" />
      {state.error && <p className="error" role="alert">{state.error}</p>}
      <button type="submit" disabled={pending}>{pending ? "Creating…" : "Create organisation"}</button>
    </form>
  );
}

export function CreateKeyForm() {
  const [state, action, pending] = useActionState<FormState, FormData>(createKeyAction, {});
  return (
    <>
      <form action={action} className="row">
        <div className="field">
          <label htmlFor="key-name">Name</label>
          <input id="key-name" name="name" maxLength={100} placeholder="Production server" />
        </div>
        <div className="field">
          <label htmlFor="key-mode">Mode</label>
          <select id="key-mode" name="mode" defaultValue="test">
            <option value="test">Test</option>
            <option value="live">Live</option>
          </select>
        </div>
        <button type="submit" disabled={pending}>{pending ? "Creating…" : "Create key"}</button>
      </form>
      {state.error && <p className="error" role="alert">{state.error}</p>}
      <NewKey state={state} />
    </>
  );
}

export function KeyActions({ id, prefix }: { id: string; prefix: string }) {
  const [rotated, rotate, rotating] = useActionState<FormState, FormData>(rotateKeyAction, {});
  const [revoked, revoke, revoking] = useActionState<FormState, FormData>(revokeKeyAction, {});
  const confirmFirst = (what: string) => (e: React.FormEvent<HTMLFormElement>) => {
    if (!window.confirm(`${what} ${prefix}…? Servers using it stop working at once.`)) e.preventDefault();
  };
  return (
    <div className="actions">
      <form action={rotate} onSubmit={confirmFirst("Rotate")}>
        <input type="hidden" name="id" value={id} />
        <button type="submit" className="quiet" disabled={rotating}>Rotate</button>
      </form>
      <form action={revoke} onSubmit={confirmFirst("Revoke")}>
        <input type="hidden" name="id" value={id} />
        <button type="submit" className="quiet danger" disabled={revoking}>Revoke</button>
      </form>
      {(rotated.error || revoked.error) && <p className="error" role="alert">{rotated.error ?? revoked.error}</p>}
      <NewKey state={rotated} />
    </div>
  );
}
