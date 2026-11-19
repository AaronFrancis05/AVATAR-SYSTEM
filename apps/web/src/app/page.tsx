import type { ReactNode } from "react";
import { CookieSettingsLink } from "./_landing/cookie-notice";
import { HeroScene } from "./_landing/hero-scene";
import { Icon, type IconName, LogoMark } from "./_landing/icons";
import s from "./_landing/landing.module.css";

// Landing v3, approved by Aaron 2026-11-19 (Figma node 85:426). The hero is the studio-desk scene
// rendered in Blender (infra/modal/desk_app.py); media copied in by tools/design/publish_landing_assets.py.
// Facts only from PRODUCT.md: no customers, logos or prices beyond the free pilot are claimed.

export const metadata = {
  title: { absolute: "Avatar Platform · Talking avatars in Luganda, Swahili and English" },
  description:
    "A person speaks and an avatar answers out loud, with a face, a voice and captions. Built for classrooms, front desks and creators, starting with Luganda and Swahili.",
};

function MediaCard({ title, desc, icon, media, className = "" }: {
  title: string; desc: string; icon: IconName; media: ReactNode; className?: string;
}) {
  return (
    <figure className={s.mediaCard}>
      <div className={`${s.media} ${className}`}>{media}</div>
      <figcaption className={s.caption}>
        <span className={s.tile}><Icon name={icon} /></span>
        <span>
          <strong>{title}</strong>
          <span>{desc}</span>
        </span>
      </figcaption>
    </figure>
  );
}

function SectionHead({ id, over, title, note }: { id: string; over: string; title: [string, string]; note: string }) {
  return (
    <div className={s.sectionHead}>
      <div>
        <p className={s.overline}>{over}</p>
        <h2 id={id} className={`${s.head} ${s.h2}`}>{title[0]}<br />{title[1]}</h2>
      </div>
      <p className={s.note}>{note}</p>
    </div>
  );
}

export default function Home() {
  return (
    <div className={s.page}>
      <header className={s.nav}>
        <a className={s.brand} href="/">
          <LogoMark />
          Avatar Platform
        </a>
        <nav className={s.links} aria-label="Main">
          <a href="#story">Product</a>
          <a href="#use-cases">Use cases</a>
          <a href="/api/v1/openapi.json">Developers</a>
          <a href="#consent">Safety</a>
          <a href="#pilot">Pricing</a>
        </nav>
        <div className={s.navActions}>
          <a className={`${s.btn} ${s.btnSm} ${s.ghost}`} href="/login">Sign in</a>
          <a className={`${s.btn} ${s.btnSm} ${s.primary}`} href="/login">Start a pilot</a>
        </div>
      </header>

      <main className={s.main}>
        <section className={s.hero} aria-labelledby="hero-title">
          <div className={s.heroRow}>
            <div className={s.heroTitle}>
              <p className={s.overline}>Live talking avatars · Luganda · Swahili · English</p>
              <h1 id="hero-title" className={`${s.head} ${s.h1}`}>Talks back,<br />in your language.</h1>
            </div>
            <div className={s.lede}>
              <p>
                A person speaks. An avatar answers out loud, with a face, a voice and captions, in about a second
                and a half. Built for classrooms, front desks and creators, starting with Luganda and Swahili.
              </p>
              <div className={s.ctas}>
                <a className={`${s.btn} ${s.primary}`} href="/login">Start a free pilot</a>
                <a className={`${s.btn} ${s.secondary}`} href="#story">See how a session runs</a>
              </div>
            </div>
          </div>
          <HeroScene />
        </section>

        <section id="story" className={s.section} aria-labelledby="story-title">
          <SectionHead id="story-title" over="One scroll" title={["From the desk", "to a live session."]}
            note="The hero is one Blender scene. On load the camera settles over the desk; as you scroll it drops into the phone, and the phone screen hands over to the session itself." />
          <div className={s.grid}>
            <MediaCard className={s.mediaImage} icon="video" title="Load: the camera settles over the desk" desc="The first second and a half, played once"
              media={<img src="/landing/hero/scroll/0001.webp" alt="" loading="lazy" />} />
            <MediaCard className={s.mediaImage} icon="captions" title="Captions arrive word by word, in Luganda" desc="The nine-second loop"
              media={<img src="/landing/hero/hero-still-reduced-motion.webp" alt="" loading="lazy" />} />
            <MediaCard className={s.mediaImage} icon="mic" title="The phone screen becomes the session" desc="Where the scroll ends"
              media={<img src="/landing/hero/scroll/0045.webp" alt="" loading="lazy" />} />
          </div>
        </section>

        <section id="use-cases" className={s.section} aria-labelledby="use-title">
          <SectionHead id="use-title" over="Use cases" title={["One avatar,", "every room it is in."]}
            note="Set it up to your own specification: instructions, knowledge files, a voice and a language. Every avatar is labelled as AI, on every screen." />
          <div className={s.grid}>
            <MediaCard icon="book" title="Schools and tutors" desc="Lessons and practice out loud" media={
              <div className={s.panel}>
                <span className={`${s.badge} ${s.badgeBrand}`} style={{ alignSelf: "flex-start" }}>SWAHILI</span>
                <p className={`${s.head} ${s.eq}`}>½ + ¼ = ¾</p>
                <p className={s.band} lang="sw">Habari! Tuanze somo la leo.</p>
                <p className={s.small}>Hello! Let&apos;s start today&apos;s lesson.</p>
              </div>} />
            <MediaCard icon="mic" title="Clinics and front desks" desc="Routine questions, answered out loud" media={
              <div className={s.panel}>
                <div className={s.bubble}><p className={s.overline}>Visitor</p><p>What time do you open on Saturday?</p></div>
                <div className={`${s.bubble} ${s.bubbleBlue}`}><p className={s.overline}>Avatar · speaking</p><p>We open at eight in the morning, Monday to Saturday.</p></div>
                <span className={`${s.badge} ${s.badgeBrand} ${s.badgeSpeaking}`} style={{ alignSelf: "flex-start" }}>Speaking</span>
              </div>} />
            <MediaCard icon="video" title="Content creators" desc="Script to video, with content credentials" media={
              <div className={s.panel}>
                <p className={s.overline}>Script · take 01</p>
                <p><strong>Three ways to save water at home this dry season.</strong></p>
                <div className={s.timeline} aria-hidden="true">
                  {[60, 90, 40, 70, 50].map((w) => <i key={w} className={w === 90 ? s.on : undefined} style={{ flex: w }} />)}
                </div>
                <div className={s.badges}>
                  <span className={`${s.badge} ${s.badgeNeutral}`}>Rendered 0:42</span>
                  <span className={`${s.badge} ${s.badgeSuccess}`}>C2PA attached</span>
                </div>
              </div>} />
            <MediaCard icon="user" title="Individuals" desc="A personal avatar for your own use" media={
              <dl className={`${s.panel} ${s.rows}`}>
                {[["Persona", "Study partner"], ["Language", "Luganda"], ["Voice", "Warm, unhurried"], ["Render", "3D on your phone"]].map(([k, v]) => (
                  <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
                ))}
              </dl>} />
            <MediaCard icon="code" title="Developers" desc="One script tag, a REST API and webhooks" media={
              <div className={s.panel}>
                <p className={s.small}>index.html</p>
                <pre className={`${s.mono} ${s.code}`}>{`<script src="https://cdn.avatar.example/widget.js"\n  data-persona="clinic-desk"\n  data-lang="lg"></script>`}</pre>
                <div className={s.badges}>
                  <span className={`${s.badge} ${s.badgeNeutral} ${s.mono}`}>POST /v1/sessions</span>
                  <span className={`${s.badge} ${s.badgeSuccess}`}>201</span>
                </div>
              </div>} />
            <MediaCard icon="persona" className={s.mediaInset} title="Meet Amara, stock avatar AV-01" desc="Your own twin only with recorded, revocable consent" media={
              <>
                <span className={s.aiLabel}><b>AI</b> Avatar · not a real person</span>
                <img src="/landing/amara.webp" alt="Amara, a 3D stock avatar: a young woman with braided hair in a teal T-shirt." loading="lazy" />
              </>} />
          </div>
        </section>

        <section id="consent" className={s.consent} aria-labelledby="consent-title">
          <div className={`${s.media} ${s.consentMedia}`}>
            <div className={s.phone}>
              <p className={s.overline}>Consent · step 2 of 3</p>
              <h3 className={s.head}>Read this phrase out loud, on camera.</h3>
              <div className={s.camera}><span className={`${s.badge} ${s.badgeLive}`}>REC 00:04</span></div>
              <div className={s.phrase}>
                <p>Seven green mangoes cross the river.</p>
                <span className={s.small}>A new random phrase every time.</span>
              </div>
            </div>
          </div>
          <div className={s.steps}>
            <p className={s.overline}>Consent first</p>
            <h2 id="consent-title" className={`${s.head} ${s.h2}`}>Nobody&apos;s face<br />without their say-so.</h2>
            <ol>
              {[
                ["01", "They read a random phrase on camera", "From their own phone, so a photo or an old video cannot pass."],
                ["02", "We record it and keep it with the avatar", "Every avatar of a real person points back to one consent record."],
                ["03", "They revoke it with one link", "Revoking deletes everything made from their likeness, and they get a deletion certificate."],
              ].map(([n, t, d]) => (
                <li key={n}><span className={s.mono}>{n}</span><div><strong>{t}</strong><p>{d}</p></div></li>
              ))}
            </ol>
          </div>
        </section>

        <section id="pilot" className={s.pilotWrap} aria-labelledby="pilot-title">
          <div className={s.pilot}>
            <div>
              <h2 id="pilot-title" className={s.head}>Free while we&apos;re in pilot.</h2>
              <p>30 live minutes and 5 video minutes a month. Test mode only: no card needed, nothing is charged.</p>
            </div>
            <a className={`${s.btn} ${s.secondary}`} href="/login">Start a free pilot</a>
          </div>
        </section>
      </main>

      <footer className={s.footer}>
        <div>
          <a className={s.brand} href="/"><LogoMark />Avatar Platform</a>
          <p>Every avatar is labelled as AI. Every export carries content credentials (C2PA).</p>
        </div>
        <nav className={s.footCols} aria-label="Footer">
          <ul><li>Product</li><li><a href="#story">Live sessions</a></li><li><a href="#use-cases">Script to video</a></li><li><a href="#pilot">Pricing</a></li></ul>
          <ul><li>Developers</li><li><a href="/api/v1/openapi.json">API reference</a></li><li><a href="/dashboard/keys">API keys</a></li></ul>
          <ul><li>Your data</li><li><a href="/privacy">Privacy policy</a></li><li><CookieSettingsLink className={s.linkButton} /></li><li><a href="/privacy#your-face-and-voice">Revoke consent</a></li></ul>
        </nav>
      </footer>
    </div>
  );
}
