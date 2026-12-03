import { ABUSE_CATEGORIES, TARGET_TYPES } from "@/server/abuse";
import { pageMeta } from "@/server/seo";
import { ReportForm } from "./form";

// Public abuse report (FR-SAF-05). Anyone who meets one of our avatars, in a call, a video or on a
// customer's site, can report it here without an account; we act within 48 hours.
export const metadata = pageMeta({
  title: "Report an avatar",
  path: "/report",
  description:
    "Tell us if an avatar said something harmful, pretended to be a real person, or uses your face or voice without consent. We review every report within 48 hours.",
});

export default function Report() {
  return (
    <>
      <header className="bar">
        <a className="wordmark" href="/" style={{ color: "var(--ink)", textDecoration: "none" }}>Remwa Avatars</a>
      </header>
      <main className="narrow" style={{ maxWidth: "40rem" }}>
        <h1>Report an avatar</h1>
        <p className="lede">
          Our avatars are AI. If one said or showed something harmful, pretended to be a real person, or uses your
          face or voice without your consent, tell us. We review every report within 48 hours.
        </p>
        <ReportForm categories={{ ...ABUSE_CATEGORIES }} targets={{ ...TARGET_TYPES }} />
        <p className="lede" style={{ fontSize: "0.875rem", marginTop: "1.5rem" }}>
          If someone is in danger now, contact the police first. How we handle what you send is in
          our <a href="/privacy">privacy policy</a>.
        </p>
      </main>
    </>
  );
}
