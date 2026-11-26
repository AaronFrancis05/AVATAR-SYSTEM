import { RevokeForm } from "./form";

// Withdrawing consent (FR-CNS-04, FR-AVT-07). A person whose face or voice we made an avatar from
// can stop it at any time with the code on their consent link or card, without an account. The link
// only fills in the code: nothing happens until they press the button, so a mail scanner opening
// the link cannot revoke anything.
export const metadata = { title: "Withdraw consent", robots: { index: false } };
export const dynamic = "force-dynamic";

export default async function Revoke({ searchParams }: { searchParams: Promise<{ code?: string }> }) {
  const { code = "" } = await searchParams;
  return (
    <>
      <header className="bar">
        <a className="wordmark" href="/" style={{ color: "var(--ink)", textDecoration: "none" }}>Remwa Avatars</a>
      </header>
      <main className="narrow" style={{ maxWidth: "40rem" }}>
        <h1>Withdraw consent for your face and voice</h1>
        <p className="lede">
          If an avatar or voice was made from you, you can stop it at any time. Within 10 minutes every avatar, voice and
          assistant made from you stops working, live calls using them end, and the files made from your likeness are
          deleted. You get a deletion certificate on this page.
        </p>
        <RevokeForm code={code.slice(0, 200)} />
        <p className="lede" style={{ fontSize: "0.875rem", marginTop: "1.5rem" }}>
          Lost your code? Use the <a href="/report">report form</a>, choose &ldquo;Uses my face or voice without my
          consent&rdquo;, and we will confirm who you are and withdraw it for you.
        </p>
      </main>
    </>
  );
}
