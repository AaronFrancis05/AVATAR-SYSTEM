import { mfaRequiredFor } from "@/server/auth-policy";
import { membership } from "@/server/dashboard";
import { requireUser } from "@/server/session";
import s from "../../_app/app.module.css";
import { NewPasswordForm } from "../../_auth/auth-forms";
import a from "../../_auth/auth.module.css";
import { removeFactor } from "./actions";
import { Enroll } from "./enroll";

export const metadata = { title: "Security" };
export const dynamic = "force-dynamic";

const when = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC" : "Never";

const METHOD: Record<string, string> = { email: "Email and password or link", google: "Google", github: "GitHub" };

// Account security and the person's own data (FR-AUTH-01; GDPR arts. 15 to 17, Uganda DPPA ss. 24 to 26).
export default async function SecurityPage({ searchParams }: { searchParams: Promise<{ required?: string; next?: string }> }) {
  const { required, next: asked } = await searchParams;
  // Where to go once the app is set up (the welcome flow sends new owners here first). Dashboard
  // paths only, so the link can never lead off the site.
  const next = asked && /^\/dashboard(\/[\w-]+)*(\?[\w=&%.-]*)?$/.test(asked) ? asked : undefined;
  const { user, who } = await requireUser({ mfaSetup: true });
  const [{ data: me }, { data: factors }, m] = await Promise.all([
    user.auth.getUser(), user.auth.mfa.listFactors(), membership(user, who.id),
  ]);
  const totp = factors?.totp.filter((f) => f.status === "verified") ?? [];
  const mustHave = mfaRequiredFor(m?.role);
  const methods = [...new Set((me.user?.identities ?? []).map((i) => METHOD[i.provider] ?? i.provider))];

  return (
    <div className={s.page} style={{ maxWidth: "48rem" }}>
      <h1 className={s.head} style={{ fontSize: "2.25rem", margin: "1rem 0 0.5rem" }}>Security</h1>
      <p className="lede">Signed in as {who.email}. Last sign-in {when(me.user?.last_sign_in_at)}.</p>

      {required && totp.length === 0 && (
        <p className={a.warn} role="alert">
          As {m?.role === "admin" ? "an admin" : "the owner"} of {m?.orgName}, you can issue API keys and manage consent
          records, so your account needs a second step at sign-in. Set up an authenticator app to continue.
        </p>
      )}

      <section className={`${s.card} ${a.section}`} aria-labelledby="mfa">
        <h2 id="mfa" style={{ margin: 0 }}>Two-step sign-in</h2>
        <span className={a.status} data-on={totp.length > 0}>{totp.length > 0 ? "On: authenticator app" : "Off"}</span>
        <p className={s.muted} style={{ margin: 0 }}>
          After your password, email link or Google or GitHub, you enter a code from an app on your phone. A stolen
          password alone then cannot open your account.
          {mustHave ? " Required for owners and admins." : ""}
        </p>
        {next && totp.length > 0 && (
          <div className={a.actions}>
            <span>Your account is protected. Carry on setting up your avatar.</span>
            <a className={`${s.btn} ${s.primary}`} href={next}>Continue</a>
          </div>
        )}
        {totp.length === 0 ? <Enroll next={next} /> : totp.map((f) => (
          <div key={f.id} className={a.actions}>
            <span>{f.friendly_name ?? "Authenticator app"}, added {when(f.created_at)}</span>
            {!mustHave && (
              <form action={removeFactor}>
                <input type="hidden" name="factorId" value={f.id} />
                <button type="submit" className={`${s.btn} ${s.sm} ${s.secondary}`}>Remove</button>
              </form>
            )}
          </div>
        ))}
      </section>

      <section className={`${s.card} ${a.section}`} aria-labelledby="password" style={{ marginTop: "1.25rem" }}>
        <h2 id="password" style={{ margin: 0 }}>Password</h2>
        <p className={s.muted} style={{ margin: 0 }}>
          You sign in with: {methods.join(", ") || "Email link"}. Setting a password here also lets you sign in with
          email and password. Saving it signs you out on every other device.
        </p>
        <div style={{ maxWidth: "26rem" }}><NewPasswordForm email={who.email} submit="Save password" /></div>
      </section>

      <section className={`${s.card} ${a.section}`} aria-labelledby="sessions" style={{ marginTop: "1.25rem" }}>
        <h2 id="sessions" style={{ margin: 0 }}>Signed-in devices</h2>
        <p className={s.muted} style={{ margin: 0 }}>Lost a phone or used a shared computer? Sign out everywhere, including here.</p>
        <form action="/auth/signout" method="post">
          <input type="hidden" name="scope" value="global" />
          <button type="submit" className={`${s.btn} ${s.secondary}`}>Sign out on all devices</button>
        </form>
      </section>

      <section className={`${s.card} ${a.section}`} aria-labelledby="data" style={{ marginTop: "1.25rem" }}>
        <h2 id="data" style={{ margin: 0 }}>Your data</h2>
        <p className={s.muted} style={{ margin: 0 }}>
          For your account we keep your email, how you sign in, when you last signed in, and the answers from the welcome
          steps. If you use Google or GitHub, we also get the name and picture on that account. You can ask for a copy,
          a correction or deletion, and we answer within 30 days. Details are in the <a href="/privacy">privacy policy</a>.
        </p>
      </section>
    </div>
  );
}
