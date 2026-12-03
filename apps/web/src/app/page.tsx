import { jsonLdHtml, pageMeta, productJsonLd, SITE_DESCRIPTION, SITE_NAME, SITE_TAGLINE } from "@/server/seo";
import { AccountActions, StartLink } from "./_landing/account";
import { CookieSettingsLink } from "./_landing/cookie-notice";
import { LogoMark } from "./_landing/icons";
import s from "./_landing/landing.module.css";
import { AudienceTour } from "./_landing/motion/audience-tour";
import { HeroStage } from "./_landing/motion/hero-stage";
import { SmoothScroll } from "./_landing/motion/smooth-scroll";
import AnimatedContent from "./_landing/reactbits/AnimatedContent";
import Magnet from "./_landing/reactbits/Magnet";
import RotatingText from "./_landing/reactbits/RotatingText";
import ScrollStack, { ScrollStackItem } from "./_landing/reactbits/ScrollStack";

// Landing v5 (Aaron, 2026-11-19): same warm tinted ground, richer outside assets and motion.
// 3D scenes: avatar-assets/scripts/blender/export/render_audience_scenes.py (Poly Haven props, CC0);
// floating props: 3dicons (CC0); motion: GSAP ScrollTrigger + Lenis + React Bits components.
// Media copied in by tools/design/publish_landing_v5.py. Facts only from PRODUCT.md: no customers,
// logos or prices beyond the free pilot are claimed.

export const metadata = pageMeta({
  title: `${SITE_NAME} · ${SITE_TAGLINE}`,
  absoluteTitle: true,
  description: SITE_DESCRIPTION,
  path: "/",
});

const STEPS = [
  { n: "01", prop: "computer", tint: "sky", title: "Pick an avatar",
    body: "Start with Amara or Daniel, our own 3D avatars, and choose the languages it speaks." },
  { n: "02", prop: "file-text", tint: "sand", title: "Give it what it knows",
    body: "Upload your FAQ, lesson notes or price list. It answers from those and says when it does not know." },
  { n: "03", prop: "link", tint: "sage", title: "Share a link or embed it",
    body: "Send the link, put it on a kiosk, or paste one line of code to add it to your website." },
] as const;

function Prop({ name, className = "" }: { name: string; className?: string }) {
  return <img className={`${s.propStatic} ${className}`} src={`/landing/v5/props/${name}.webp`} width={320} height={320} alt="" loading="lazy" />;
}

export default function Home() {
  return (
    <div className={s.page}>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdHtml(productJsonLd()) }} />
      <SmoothScroll />
      <header className={s.navWrap}>
        <div className={s.nav}>
          <a className={s.brand} href="/"><LogoMark />Remwa Avatars</a>
          <nav className={s.links} aria-label="Main">
            <a href="#audiences">Use cases</a>
            <a href="#how">How it works</a>
            <a href="#consent">Safety</a>
            <a href="/pricing">Pricing</a>
            <a href="/docs/api">Developers</a>
          </nav>
          <div className={s.navActions}>
            <AccountActions cls={{ ghost: `${s.btn} ${s.btnSm} ${s.ghost}`, primary: `${s.btn} ${s.btnSm} ${s.primary}` }}>
              <a className={`${s.btn} ${s.btnSm} ${s.ghost}`} href="/login">Sign in</a>
              <a className={`${s.btn} ${s.btnSm} ${s.primary}`} href="/start">Join the pilot</a>
            </AccountActions>
          </div>
        </div>
      </header>

      <main>
        <section className={s.hero} aria-labelledby="hero-title">
          <h1 id="hero-title" className={`${s.head} ${s.h1}`}>
            <span className={s.h1Row}>Avatars that
              <RotatingText texts={["teach", "inform", "present", "serve"]} mainClassName={s.rotate}
                staggerFrom="last" staggerDuration={0.025} rotationInterval={2400} effect="slide"
                splitLevelClassName={s.rotateSplit} />
            </span>
            in Luganda, Swahili and English.
          </h1>
          <p className={s.lede}>
            Pick an avatar, give it what your team knows, and share a link. It answers out loud, with a face,
            a voice and captions, in about a second and a half.
          </p>
          <div className={s.ctas}>
            <Magnet padding={60} magnetStrength={4}><StartLink className={`${s.btn} ${s.primary}`}>Start free</StartLink></Magnet>
            <a className={`${s.btn} ${s.secondary}`} href="#audiences">See who it is for</a>
          </div>
          <HeroStage />
        </section>

        <AudienceTour />

        <section id="how" className={s.section} aria-labelledby="how-title">
          <div className={s.sectionHead}>
            <div>
              <p className={s.overline}>How it works</p>
              <h2 id="how-title" className={`${s.head} ${s.h2}`}>Live in an afternoon.</h2>
            </div>
            <p className={s.note}>Three steps, no code needed. Developers get an API and a widget too.</p>
          </div>
          <ScrollStack useWindowScroll smoothScroll={false} itemDistance={120} itemStackDistance={28}
            stackPosition="18%" itemScale={0.04} baseScale={0.88} dimAmount={0.04} className={s.stack}>
            {STEPS.map((st) => (
              <ScrollStackItem key={st.n} itemClassName={`${s.stepCard} ${s[st.tint]}`}>
                <div className={s.stepCopy}>
                  <span className={`${s.head} ${s.stepNum}`}>{st.n}</span>
                  <h3 className={`${s.head} ${s.h3}`}>{st.title}</h3>
                  <p>{st.body}</p>
                </div>
                <Prop name={st.prop} className={s.stepProp} />
              </ScrollStackItem>
            ))}
          </ScrollStack>
        </section>

        <section id="consent" className={s.section} aria-labelledby="box-title">
          <div className={s.sectionHead}>
            <div>
              <p className={s.overline}>Built for East Africa</p>
              <h2 id="box-title" className={`${s.head} ${s.h2}`}>What comes in the box.</h2>
            </div>
          </div>
          <div className={s.bento}>
            <AnimatedContent className={`${s.tile} ${s.tileWide} ${s.sky}`} distance={60} duration={0.9} ease="power3.out">
              <Prop name="chat-bubble" className={s.tileProp} />
              <p className={s.overline}>Captions</p>
              <h3 className={`${s.head} ${s.h3}`}>Every reply, captioned in three languages.</h3>
              <ul className={s.captions}>
                <li className={s.captionOn}><span>LUGANDA</span><span lang="lg">Oli otya? Nkuyambe ntya leero?</span></li>
                <li><span>SWAHILI</span><span lang="sw">Habari! Nikusaidie vipi leo?</span></li>
                <li><span>ENGLISH</span><span>Hello, how can I help you today?</span></li>
              </ul>
            </AnimatedContent>
            <AnimatedContent className={`${s.tile} ${s.clay}`} distance={60} duration={0.9} delay={0.1} ease="power3.out">
              <Prop name="shield" className={s.tileProp} />
              <p className={s.overline}>Consent</p>
              <h3 className={`${s.head} ${s.h3}`}>A real face only with consent.</h3>
              <p>An avatar of a real person needs them on camera reading a random phrase. One link revokes it, and within 10 minutes it stops working and its files are deleted.</p>
            </AnimatedContent>
            <AnimatedContent className={`${s.tile} ${s.surface}`} distance={60} duration={0.9} ease="power3.out">
              <Prop name="bulb" className={s.tileProp} />
              <p className={s.overline}>Sign language</p>
              <h3 className={`${s.head} ${s.h3}`}>From real signers, after the pilot.</h3>
              <p>We never generate signs. Every clip will be recorded by a credited signer.</p>
            </AnimatedContent>
            <AnimatedContent className={`${s.tile} ${s.sage}`} distance={60} duration={0.9} delay={0.1} ease="power3.out">
              <Prop name="calender" className={s.tileProp} />
              <p className={s.overline}>Usage</p>
              <h3 className={`${s.head} ${s.h3}`}>Every minute, counted.</h3>
              <p>Minutes, reply times and cost per session, per avatar, in one place.</p>
            </AnimatedContent>
            <AnimatedContent className={`${s.tile} ${s.surface}`} distance={60} duration={0.9} delay={0.2} ease="power3.out">
              <Prop name="map-pin" className={s.tileProp} />
              <p className={s.overline}>Where data lives</p>
              <h3 className={`${s.head} ${s.h3}`}>Stored in Stockholm, EU.</h3>
              <p>Storage and our speech and video servers run in Sweden. <a href="/privacy">The privacy page</a> lists every provider.</p>
            </AnimatedContent>
          </div>
        </section>

        <section id="pilot" className={s.pilotWrap} aria-labelledby="pilot-title">
          <div className={s.pilot}>
            <Prop name="rocket" className={s.pilotRocket} />
            <Prop name="star" className={s.pilotStar} />
            <h2 id="pilot-title" className={`${s.head} ${s.h2}`}>30 live minutes and 5 video minutes, free.</h2>
            <p>For schools, clinics, media teams and shops in Uganda while we test with real people. Test mode only: no card needed, nothing is charged.</p>
            <Magnet padding={70} magnetStrength={4}><StartLink className={`${s.btn} ${s.light}`}>Start free</StartLink></Magnet>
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
        <p className={`${s.head} ${s.bigMark}`} aria-hidden="true">REMWA AVATARS</p>
      </footer>
    </div>
  );
}
