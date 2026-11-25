import { redirect } from "next/navigation";
import { KEY_ADMIN_ROLES, listKeys, membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import s from "../../_app/app.module.css";
import { CreateKeyForm, KeyActions } from "./forms";

export const metadata = { title: "API keys" };
export const dynamic = "force-dynamic";

const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC" : "Never";

export default async function KeysPage() {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);

  if (!m) redirect("/welcome");

  const canManage = (KEY_ADMIN_ROLES as readonly string[]).includes(m.role);
  const keys = canManage ? await listKeys(user, m.orgId) : [];

  return (
    <div className={s.page}>
      <h1 className={s.head} style={{ fontSize: "2.25rem", margin: "1rem 0 0.5rem" }}>API keys</h1>
      <p className="lede">
        {m.orgName}. Keys go on your server only. Browsers get a short-lived client token from{" "}
        <code>POST /api/v1/sessions</code> instead.
      </p>

      {!canManage ? (
        <p className="notice">Only owners and admins manage keys. Your role is {m.role}.</p>
      ) : (
        <>
          <section aria-labelledby="new-key">
            <h2 id="new-key">New key</h2>
            <p>Test keys are for building and trying things out. Live keys are for production.</p>
            <CreateKeyForm />
          </section>

          <section aria-labelledby="all-keys">
            <h2 id="all-keys">Keys</h2>
            {keys.length === 0 ? (
              <p>No keys yet.</p>
            ) : (
              <table>
                <thead>
                  <tr><th>Key</th><th>Name</th><th>Mode</th><th>Created</th><th>Last used</th><th>Status</th><th /></tr>
                </thead>
                <tbody>
                  {keys.map((k) => (
                    <tr key={k.id} className={k.revoked_at ? "revoked" : undefined}>
                      <td data-label="Key"><code>{k.prefix}…</code></td>
                      <td data-label="Name">{k.name || "Unnamed"}</td>
                      <td data-label="Mode"><span className={`mode mode-${k.mode}`}>{k.mode}</span></td>
                      <td data-label="Created">{when(k.created_at)}</td>
                      <td data-label="Last used">{when(k.last_used_at)}</td>
                      <td data-label="Status">{k.revoked_at ? `Revoked ${when(k.revoked_at)}` : "Active"}</td>
                      <td className="cell-actions">{!k.revoked_at && <KeyActions id={k.id} prefix={k.prefix} />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </>
      )}
    </div>
  );
}
