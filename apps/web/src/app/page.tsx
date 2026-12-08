import { jsonLdHtml, pageMeta, productJsonLd, SITE_DESCRIPTION, SITE_NAME, SITE_TAGLINE } from "@/server/seo";
import { AccountActions, StartLink } from "./_landing/account";
import { CookieSettingsLink } from "./_landing/cookie-notice";
import { LogoMark } from "./_landing/icons";
import s from "./_landing/landing.module.css";
import { LazyVideo, Reveal } from "./_landing/media";

// Landing v6 (2026-12-08), after an outside review called v5 "AI template": the 3D islands, clay icons,
// rotating headline word, pinned and stacked scroll scenes and footer wordmark are gone. In their place:
// a live-session frame with Amara's rendered loop, real documentary photographs of Uganda (CC0 or public
// domain, LICENSES.yaml LANDING-PHOTOS, so no credit line), Daniel's rendered lesson as the video example,
// and the trust section straight after the hero. Media from tools/design/publish_landing_v6.py.
// Facts only from PRODUCT.md and PLAN.md: no customers, quotes or logos are claimed. The 1.8 s badge is
// the hosted agent's measured median (1,853 ms, PLAN.md 2026-11-20), not the 1.3 s eu-north-1 figure.

export const metadata = pageMeta({
  title: `${SITE_NAME} · ${SITE_TAGLINE}`,
  absoluteTitle: true,
  description: SITE_DESCRIPTION,
  path: "/",
});

const TRUST = [
  { title: "A real face only with consent.",
    body: "An avatar of a real person needs them on camera reading a random phrase. One link revokes it: within 10 minutes it stops working and its files are deleted." },
  { title: "Labelled as AI, every time.",
    body: "Every avatar says it is an AI, and every exported video carries content credentials (C2PA) that show how it was made." },
  { title: "Stored in Stockholm, EU.",
    body: "Storage and our speech and video servers run in Sweden. The privacy page lists every provider.", link: { href: "/privacy", text: "Read the privacy page" } },
  { title: "No generated signs.",
    body: "We never generate sign language. Every sign clip will be recorded by a credited signer, after the pilot." },
  { title: "Every minute counted.",
    body: "Minutes, reply times and cost per session, per avatar, in one place. Credits stop at zero; nothing runs up a bill." },
] as const;

type UseCase = {
  key: string; title: string; body: string; uses: string;
  sample: { lang: string; langCode?: string; line: string; gloss?: string };
  media: { kind: "photo"; src: string; alt: string; caption: string } | { kind: "video"; name: string; poster: string; label: string; caption: string };
};

const USES: UseCase[] = [
  {
    key: "education", title: "Lessons that answer back.",
    body: "A tutor that explains, quizzes and repeats in the learner's language, in class or at home. Load your lesson notes and it teaches from them, not from the internet.",
    uses: "Revision and practice, staff induction, explainer videos.",
    sample: { lang: "English", line: "Today: how plants make food from light." },
    media: { kind: "photo", src: "classroom", caption: "A reading lesson at a primary school in Uganda.",
      alt: "A teacher stands at a blackboard with Luganda reading words while a class of pupils in uniform raise their hands." },
  },
  {
    key: "health", title: "“When does the clinic open?” Answered out loud.",
    body: "Opening hours, directions and how to prepare for a visit, answered from your own notes so staff can stay with patients. Campaign messages for clinics, NGOs and councils.",
    uses: "Clinic reception, health campaigns, public notices.",
    sample: { lang: "Luganda", langCode: "lg", line: "Oli otya? Nkuyambe ntya leero?", gloss: "Hello, how can I help you today?" },
    media: { kind: "photo", src: "clinic", caption: "An antenatal clinic at Jinja Regional Referral Hospital.",
      alt: "A nurse in a pink uniform ties a measuring band around a young woman's upper arm at a clinic desk." },
  },
  {
    key: "media", title: "Paste a script, get a captioned video.",
    body: "News, lessons, product launches and public notices, rendered with captions and content credentials attached. No camera, no studio booking.",
    uses: "News readers, product videos, event promos.",
    sample: { lang: "English", line: "Add one more quarter, and that makes three quarters." },
    media: { kind: "video", name: "lesson", poster: "/landing/v6/lesson-poster.webp", caption: "Daniel, rendered from a nine-second script.",
      label: "Daniel, a Remwa 3D avatar in a grey suit, stands beside a whiteboard showing one half plus one quarter equals three quarters, and gestures toward it." },
  },
  {
    key: "service", title: "Price questions, answered at the counter.",
    body: "Banks, telecoms and shops put it on a kiosk, a website or a shared link. It answers from your price list and hands over to staff when it does not know.",
    uses: "Bank branches, telecom help, shops and markets.",
    sample: { lang: "Swahili", langCode: "sw", line: "Karibu! Nikusaidie vipi leo?", gloss: "Welcome! How can I help you today?" },
    media: { kind: "photo", src: "market", caption: "A market in central Kampala.",
      alt: "Seen from above, a busy Kampala market: stalls under umbrellas and sheets, bananas, shoppers, and two-storey shops behind." },
  },
];

const STEPS = [
  { title: "Pick an avatar", body: "Start with Amara or Daniel, our own 3D avatars, and choose the languages it speaks." },
  { title: "Give it what it knows", body: "Upload your FAQ, lesson notes or price list. It answers from those and says when it does not know." },
  { title: "Share a link or embed it", body: "Send the link, put it on a kiosk, or paste one line of code to add it to your website." },
] as const;

function Sample({ sample }: { sample: UseCase["sample"] }) {
  return (
    <figure className={s.chip}>
      <figcaption className={s.chipLang}><span className={s.liveDot} aria-hidden="true" />{sample.lang}</figcaption>
      <blockquote lang={sample.langCode}>{sample.line}</blockquote>
      {sample.gloss && <p className={s.chipGloss}>{sample.gloss}</p>}
    </figure>
  );
}

export default function Home() {
  return (
    <div className={s.page}>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdHtml(productJsonLd()) }} />
      <header className={s.navWrap}>
        <div className={s.nav}>
          <a className={s.brand} href="/"><LogoMark />Remwa Avatars</a>
          <nav className={s.links} aria-label="Main">
            <a href="#consent">Safety</a>
            <a href="#audiences">Use cases</a>
            <a href="#how">How it works</a>
            <a href="/pricing">Pricing</a>
            <a href="/docs/api">Developers</a>
          </nav>
          <div className={s.navActions}>
            <AccountActions cls={{ ghost: `${s.btn} ${s.btnSm} ${s.ghost}`, primary: `${s.btn} ${s.btnSm} ${s.primary}` }}>
              <a className={`${s.btn} ${s.btnSm} ${s.ghost}`} href="/login">Sign in</a>
              <a className={`${s.btn} ${s.btnSm} ${s.primary}`} href="/start">Start free</a>
            </AccountActions>
          </div>
        </div>
      </header>

      <main className={s.main}>
        <section className={s.hero} aria-labelledby="hero-title">
          <div className={s.heroCopy}>
            <h1 id="hero-title" className={`${s.head} ${s.h1}`}>An avatar that answers in Luganda.</h1>
            <p className={s.lede}>
              And in Swahili and English. Give it your FAQ, lesson notes or price list, and it answers out loud,
              with a face, a voice and captions, in under two seconds.
            </p>
            <div className={s.ctas}>
              <StartLink className={`${s.btn} ${s.primary}`}>Start free</StartLink>
              <a className={`${s.btn} ${s.secondary}`} href="#how">See how it works</a>
            </div>
          </div>

          <div className={s.session}>
            <LazyVideo name="amara-loop" poster="/landing/v6/amara-poster.webp" width={720} height={720} className={s.sessionVideo}
              label="Amara, a Remwa 3D avatar in a teal top, listens and breathes in a live session." />
            <p className={s.sessionTag}>AI avatar · Amara</p>
            <p className={s.sessionTime}>Replied in 1.8 s</p>
            <div className={s.sessionCaption}>
              <Sample sample={{ lang: "Luganda", langCode: "lg", line: "Oli otya? Nkuyambe ntya leero?", gloss: "Hello, how can I help you today?" }} />
            </div>
          </div>
        </section>

        <section id="consent" className={s.trust} aria-labelledby="trust-title">
          <div className={s.trustInner}>
            <div className={s.trustHead}>
              <h2 id="trust-title" className={`${s.head} ${s.h2}`}>Consent first, and you can take it back.</h2>
              <p className={s.note}>The rules we built in before the first customer, not after.</p>
            </div>
            <Reveal as="ul" className={s.trustList}>
              {TRUST.map((t) => (
                <li key={t.title}>
                  <h3 className={`${s.head} ${s.h3}`}>{t.title}</h3>
                  <p>{t.body}{"link" in t && <> <a href={t.link.href}>{t.link.text}</a>.</>}</p>
                </li>
              ))}
            </Reveal>
          </div>
        </section>

        <section id="audiences" className={s.section} aria-labelledby="uses-title">
          <div className={s.sectionHead}>
            <h2 id="uses-title" className={`${s.head} ${s.h2}`}>One avatar, four kinds of work.</h2>
            <p className={s.note}>The same avatar, voice and languages, set up for the room it works in.</p>
          </div>
          <div className={s.uses}>
            {USES.map((u) => (
              <Reveal key={u.key} className={s.use}>
                <figure className={s.useMedia}>
                  {u.media.kind === "photo"
                    ? <img src={`/landing/v6/${u.media.src}-1600.webp`} srcSet={`/landing/v6/${u.media.src}-800.webp 800w, /landing/v6/${u.media.src}-1600.webp 1600w`}
                        sizes="(min-width: 960px) 58vw, 100vw" width={1600} height={1066} alt={u.media.alt} loading="lazy" decoding="async" />
                    : <LazyVideo name={u.media.name} poster={u.media.poster} width={1600} height={900} label={u.media.label} />}
                  <figcaption>{u.media.caption}</figcaption>
                </figure>
                <div className={s.useCopy}>
                  <h3 id={`use-${u.key}`} className={`${s.head} ${s.h3}`}>{u.title}</h3>
                  <p>{u.body}</p>
                  <p className={s.useFor}>{u.uses}</p>
                  <Sample sample={u.sample} />
                </div>
              </Reveal>
            ))}
          </div>
        </section>

        <section id="how" className={s.section} aria-labelledby="how-title">
          <div className={s.sectionHead}>
            <h2 id="how-title" className={`${s.head} ${s.h2}`}>Set up in an afternoon, without code.</h2>
            <p className={s.note}>Developers get an <a href="/docs/api">API</a> and a one-line widget too.</p>
          </div>
          <Reveal as="ol" className={s.steps}>
            {STEPS.map((st) => (
              <li key={st.title}>
                <h3 className={`${s.head} ${s.h3}`}>{st.title}</h3>
                <p>{st.body}</p>
              </li>
            ))}
          </Reveal>
        </section>

        <section id="pilot" className={s.pilotWrap} aria-labelledby="pilot-title">
          <div className={s.pilot}>
            <h2 id="pilot-title" className={`${s.head} ${s.h2}`}>30 live and 5 video minutes, free.</h2>
            <div className={s.pilotBody}>
              <p>For schools, clinics, media teams and shops in Uganda while we test with real people. No card needed, nothing is charged.</p>
              <StartLink className={`${s.btn} ${s.light}`}>Start free</StartLink>
            </div>
          </div>
        </section>
      </main>

      <footer className={s.footer}>
        <div className={s.footTop}>
          <div className={s.footBrand}>
            <a className={s.brand} href="/"><LogoMark />Remwa Avatars</a>
            <p>Talking avatars for teaching, health, media and customer service in Luganda, Swahili and English. Every avatar is labelled as AI; every export carries content credentials (C2PA).</p>
          </div>
          <nav className={s.footCols} aria-label="Footer">
            <ul><li>Product</li><li><a href="#audiences">Use cases</a></li><li><a href="#how">How it works</a></li><li><a href="/pricing">Pricing</a></li></ul>
            <ul><li>Developers</li><li><a href="/docs/api">API reference</a></li><li><a href="/dashboard/keys">API keys</a></li></ul>
            <ul><li>Trust</li><li><a href="/privacy#your-face-and-voice">Consent and revoking</a></li><li><a href="#consent">Sign language policy</a></li><li><a href="/privacy#where-it-is-processed">Where data lives</a></li><li><a href="/report">Report an avatar</a></li></ul>
            <ul><li>Legal</li><li><a href="/privacy">Privacy policy</a></li><li><CookieSettingsLink className={s.linkButton} /></li></ul>
          </nav>
        </div>
        <div className={s.footMeta}>
          <span>© 2026 Remwa Avatars.</span>
        </div>
      </footer>
    </div>
  );
}
