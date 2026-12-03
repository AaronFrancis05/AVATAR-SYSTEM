import { pageMeta } from "@/server/seo";
import s from "../_app/app.module.css";
import { AccountActions } from "../_landing/account";
import { Icon, LogoMark } from "../_landing/icons";

export const metadata = pageMeta({
  title: "Pricing",
  path: "/pricing",
  description:
    "Join the Remwa Avatars pilot free: 30 minutes of live talk and 5 minutes of video every month, with stock avatars speaking Luganda, Swahili and English.",
});

// Pricing (Figma "v4 · Pricing", node 113:53). v1.0 is a free pilot (docs/build-plan.md): free
// tier of 30 live and 5 video minutes a month; paid plans wait for the items under "Not met by
// Day 5", so they show no prices.
const PLANS = [
  {
    name: "Pilot", tag: "OPEN NOW", price: "Free", note: "Every month during the pilot", prop: "rocket", featured: true,
    items: ["30 minutes of live talk", "5 minutes of video", "Stock avatars", "Luganda, Swahili and English, with captions", "API keys for your own app"],
    cta: { label: "Join the pilot", href: "/start" },
  },
  {
    name: "Team", tag: "AFTER THE PILOT", price: "Prepaid", note: "Buy minutes as you need them", prop: "star", featured: false,
    items: ["Everything in the pilot", "More live and video minutes", "Teammates in one workspace"],
    cta: null,
  },
  {
    name: "Organisation", tag: "AFTER THE PILOT", price: "Talk to us", note: "For larger rollouts", prop: "computer", featured: false,
    items: ["Everything in Team", "An avatar of your own spokesperson, with their consent on record", "Help with setup"],
    cta: null,
  },
] as const;

const FAQ = [
  ["What counts as a minute?", "Time the avatar spends in a live conversation, or the length of a finished video. Minutes reset at the start of each month."],
  ["What happens when the pilot minutes run out?", "Nothing is charged during the pilot. If you need more minutes, ask your pilot contact."],
  ["Can I use a real person as my avatar?", "Not during the pilot. Later, only with that person's consent on record."],
  ["Which languages work?", "Luganda, Swahili and English. Replies are captioned in the language they are spoken in."],
] as const;

export default function PricingPage() {
  return (
    <div className={s.root}>
      <header className={s.topbar}>
        <a className={s.brand} href="/"><LogoMark size={28} /><span className={s.brandText}>Remwa Avatars</span></a>
        <div className={s.pills}>
          <AccountActions cls={{ ghost: `${s.btn} ${s.sm} ${s.ghost}`, primary: `${s.btn} ${s.sm} ${s.primary}` }}>
            <a className={`${s.btn} ${s.sm} ${s.ghost}`} href="/login">Sign in</a>
            <a className={`${s.btn} ${s.sm} ${s.primary}`} href="/start">Join the pilot</a>
          </AccountActions>
        </div>
      </header>
      <main className={s.pricing}>
        <div className={s.priceHead}>
          <p className={s.overline}>Pricing</p>
          <h1 className={s.head}>Free while we pilot.</h1>
          <p className={s.muted} style={{ fontSize: "1.125rem", margin: 0 }}>
            Start with the pilot today. Paid plans open once the pilot ends, and prices will be set then.
          </p>
        </div>

        <div className={s.plans}>
          {PLANS.map((p) => (
            <section key={p.name} className={`${s.plan} ${p.featured ? s.planFeatured : ""}`} aria-labelledby={`plan-${p.name}`}>
              <img className={`${s.prop} ${s.planProp}`} src={`/landing/v5/props/${p.prop}.webp`} alt="" width={160} height={160} />
              <div className={s.planTop}>
                <h2 id={`plan-${p.name}`} className={s.head} style={{ fontSize: "1.5rem" }}>{p.name}</h2>
              </div>
              <span className={s.planTag} style={{ justifySelf: "start" }}>{p.tag}</span>
              <div>
                <p className={`${s.head} ${s.price}`}>{p.price}</p>
                <p className={s.muted} style={{ margin: "0.375rem 0 0" }}>{p.note}</p>
              </div>
              {p.cta
                ? <a className={`${s.btn} ${s.primary} ${s.wide}`} href={p.cta.href}>{p.cta.label}</a>
                : <button type="button" className={`${s.btn} ${s.secondary} ${s.wide}`} disabled>Opens after the pilot</button>}
              <ul className={s.planList}>
                {p.items.map((it) => <li key={it}><Icon name="check" size={18} />{it}</li>)}
              </ul>
            </section>
          ))}
        </div>

        <section className={s.faq} aria-labelledby="faq">
          <h2 id="faq" className={s.head} style={{ fontSize: "2rem" }}>Questions</h2>
          <div>
            {FAQ.map(([q, a]) => (
              <details key={q}><summary>{q}</summary><p>{a}</p></details>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
