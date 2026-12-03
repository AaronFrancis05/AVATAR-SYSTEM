import { pageMeta } from "@/server/seo";
import { CookieSettingsLink } from "../_landing/cookie-notice";

// Text from Figma "Public / Privacy policy" (node 40:532). A pilot draft: it needs a lawyer's review
// and the legal entity details before anyone outside the team uses the platform (PLAN.md).
export const metadata = pageMeta({
  title: "Privacy policy",
  path: "/privacy",
  description:
    "What Remwa Avatars collects, how long we keep it, where it is processed, and how anyone can withdraw consent for an avatar of their face or voice.",
});

const SECTIONS: [string, string, string][] = [
  ["who-we-are", "Who we are", "[Legal entity name, address and registration number to be added before launch.] Contact: privacy@[domain to be confirmed]."],
  ["what-we-collect", "What we collect", "Account details (work email; a name only if you sign in with Google or GitHub). What you set up: personas, documents you upload, tools. Conversations: the audio is processed live and not stored unless a customer turns on recording and you agree; transcripts are stored. Usage: minutes, reply times and costs per session."],
  ["signing-in", "Signing in", "You sign in with your email and a password, an emailed link, or your Google or GitHub account. We store your password only as a one-way hash. With Google or GitHub we receive the email, name and profile picture on that account, and nothing else from it. Accounts are for people 18 or older. To stop password guessing we count sign-in attempts against a keyed hash of your IP address and email, never the values themselves, and delete the counts after an hour. Our sign-in provider (Supabase, Stockholm) keeps a security log of sign-ins with IP address and device. When you choose a password we check it against known breached passwords by sending only the first 5 characters of its hash to Have I Been Pwned, so neither the password nor your identity leaves our servers. If you turn on two-step sign-in, the secret for your authenticator app is stored by Supabase."],
  ["your-face-and-voice", "Your face and voice", "We make an avatar of a real person only after they read a random phrase on camera and the check passes. They can revoke at any time with their link or identity code. Within 10 minutes every avatar made from their likeness stops working, live sessions using it end, and derived files are deleted. They receive a deletion certificate."],
  ["how-long-we-keep-it", "How long we keep it", "Raw consent and training video: 30 days. Transcripts: 30 days. Rendered videos: 90 days. Session records: 1 year. Audit log of consent and safety actions: 3 years, never edited."],
  ["where-it-is-processed", "Where it is processed", "Storage and our own speech and video servers are in Stockholm, Sweden (EU). To answer you, the text of a conversation is sent to the language-model providers a customer has chosen (currently Groq and Google Gemini) and, for Luganda and Swahili speech, to Sunbird AI. Some of these process data outside the EU."],
  ["reports", "Reporting an avatar", "Anyone can report an avatar, video or call at /report without an account. We keep what you write, the link you give, and your email only if you add one, so we can tell you what we did. We do not pass your email to the company behind the avatar. Each report and our decision are kept in the audit log for 3 years. To stop floods of reports we count them against a keyed hash of your IP address, never the address itself, and delete the counts after an hour."],
  ["your-rights", "Your rights", "You can ask for a copy of your data or for it to be deleted, and we answer within 30 days. You can complain to Uganda's Personal Data Protection Office or, in the EU, your national data protection authority."],
  ["cookies", "Cookies", "Essential cookies keep you signed in and remember your language. Analytics cookies are off unless you allow them. We use no advertising cookies. Change your choice from Cookie settings at the bottom of any page."],
];

export default function Privacy() {
  return (
    <>
      <header className="bar">
        <a className="wordmark" href="/" style={{ color: "var(--ink)", textDecoration: "none" }}>Remwa Avatars</a>
      </header>
      <main className="narrow" style={{ maxWidth: "44rem" }}>
        <h1>Privacy policy</h1>
        <p className="notice" role="note">
          Draft for the pilot. It must be reviewed by a lawyer before anyone outside the team uses the platform.
        </p>
        <p className="lede">Last updated 20 November 2026</p>
        <nav aria-label="On this page">
          <p><strong>On this page</strong></p>
          <ul>{SECTIONS.map(([id, title]) => <li key={id}><a href={`#${id}`}>{title}</a></li>)}</ul>
        </nav>
        {SECTIONS.map(([id, title, body]) => (
          <section key={id} aria-labelledby={id}>
            <h2 id={id}>{title}</h2>
            <p>{body}</p>
          </section>
        ))}
        <p><CookieSettingsLink className="quiet" /></p>
      </main>
    </>
  );
}
