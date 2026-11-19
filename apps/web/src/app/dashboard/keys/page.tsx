import { KEY_ADMIN_ROLES, listKeys, membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import { CreateKeyForm, CreateOrganisationForm, KeyActions } from "./forms";

export const metadata = { title: "API keys" };
export const dynamic = "force-dynamic";

const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC" : "Never";

export default async function KeysPage() {
  const { user, who } = await requireUser();
  const m = await membership(user, who.id);

  if (!m) {
    return (
      <main className="narrow">
        <h1>Name your organisation</h1>
        <p className="lede">Keys, avatars and personas belong to an organisation. You will be its owner.</p>
        <CreateOrganisationForm />
      </main>
    );
  }

  const canManage = (KEY_ADMIN_ROLES as readonly string[]).includes(m.role);
  const keys = canManage ? await listKeys(user, m.orgId) : [];

  return (
    <main>
      <h1>API keys</h1>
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
                      <td><code>{k.prefix}…</code></td>
                      <td>{k.name || "Unnamed"}</td>
                      <td><span className={`mode mode-${k.mode}`}>{k.mode}</span></td>
                      <td>{when(k.created_at)}</td>
                      <td>{when(k.last_used_at)}</td>
                      <td>{k.revoked_at ? `Revoked ${when(k.revoked_at)}` : "Active"}</td>
                      <td>{!k.revoked_at && <KeyActions id={k.id} prefix={k.prefix} />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </>
      )}
    </main>
  );
}
