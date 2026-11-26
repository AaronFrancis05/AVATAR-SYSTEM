"use client";

import { useActionState } from "react";
import type { Certificate } from "@/server/revocation";
import { revokeAction, type RevokeState } from "./actions";

const when = (iso: string) => iso
  ? new Date(iso).toLocaleString("en-GB", { dateStyle: "long", timeStyle: "short", timeZone: "Africa/Kampala" }) + " EAT"
  : "in progress";

function CertificateView({ c }: { c: Certificate }) {
  const done = Boolean(c.completed_at);
  return (
    <section aria-label="Deletion certificate" style={{ border: "1px solid var(--rule)", borderRadius: "var(--radius)", padding: "1rem 1.25rem" }}>
      <h2 style={{ marginTop: 0 }}>Deletion certificate</h2>
      <dl style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "0.375rem 1rem", margin: 0 }}>
        <dt>Consent</dt><dd style={{ margin: 0, overflowWrap: "anywhere" }}>{c.consent_id}{c.purpose ? ` (${c.purpose})` : ""}</dd>
        <dt>Revoked</dt><dd style={{ margin: 0 }}>{when(c.revoked_at)}</dd>
        <dt>Completed</dt><dd style={{ margin: 0 }}>{done ? `${when(c.completed_at)}, ${c.minutes_taken} min later` : "Finishing within a few minutes"}</dd>
        {done && <>
          <dt>Avatars stopped</dt><dd style={{ margin: 0 }}>{c.avatars_disabled}</dd>
          <dt>Voices stopped</dt><dd style={{ margin: 0 }}>{c.voices_disabled}</dd>
          <dt>Assistants stopped</dt><dd style={{ margin: 0 }}>{c.personas_disabled}</dd>
          <dt>Live calls ended</dt><dd style={{ margin: 0 }}>{c.live_calls_ended}</dd>
          <dt>Videos withdrawn</dt><dd style={{ margin: 0 }}>{c.videos_withdrawn}</dd>
          <dt>Files deleted</dt><dd style={{ margin: 0 }}>{c.files_deleted}</dd>
        </>}
      </dl>
      {done && c.provider_voices_to_delete?.length > 0 && (
        <p>Our speech provider also holds a copy of your voice. Our team deletes it there within 2 working days.</p>
      )}
      <p style={{ marginBottom: 0 }}>Keep this page or print it. It is also kept in our audit log.</p>
    </section>
  );
}

export function RevokeForm({ code }: { code: string }) {
  const [state, action, pending] = useActionState<RevokeState, FormData>(revokeAction, {});
  if (state.certificates) {
    return (
      <div role="status" className="stack">
        <p><strong>Your consent is withdrawn.</strong> Nothing made from your face or voice can be used any more.</p>
        {state.certificates.map((c) => <CertificateView key={c.consent_id} c={c} />)}
      </div>
    );
  }
  return (
    <form action={action} className="stack">
      <label htmlFor="code">Revocation code</label>
      <input id="code" name="code" required minLength={8} maxLength={200} defaultValue={code} autoComplete="off"
        spellCheck={false} />
      {state.error && <p className="error" role="alert">{state.error}</p>}
      <button type="submit" disabled={pending}>{pending ? "Withdrawing…" : "Withdraw my consent"}</button>
    </form>
  );
}
