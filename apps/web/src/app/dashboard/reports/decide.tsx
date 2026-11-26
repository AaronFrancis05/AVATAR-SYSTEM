"use client";

import { useActionState } from "react";
import { type DecideState, decideAction } from "./actions";

export function Decide({ id, canTakeDown }: { id: string; canTakeDown: boolean }) {
  const [state, action, pending] = useActionState<DecideState, FormData>(decideAction, {});
  if (state.done) return <p role="status">{state.done}</p>;
  return (
    <form action={action} className="stack">
      <input type="hidden" name="id" value={id} />
      <label htmlFor={`note-${id}`}>Note for the record</label>
      <textarea id={`note-${id}`} name="note" rows={2} maxLength={2000}
        placeholder="What you checked and why you decided. Needed to dismiss." />
      {state.error && <p className="error" role="alert">{state.error}</p>}
      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
        {canTakeDown && (
          <button type="submit" name="intent" value="takedown" disabled={pending}>
            {pending ? "Working…" : "Take down"}
          </button>
        )}
        <button type="submit" name="intent" value="dismiss" className="quiet" disabled={pending}>Dismiss</button>
      </div>
    </form>
  );
}
