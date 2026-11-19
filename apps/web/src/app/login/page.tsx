import { LoginForm } from "./login-form";

export const metadata = { title: "Sign in" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  return (
    <main className="narrow">
      <h1>Sign in</h1>
      <p className="lede">We email you a link. Opening it signs you in and confirms the address.</p>
      {error === "link" && (
        <p className="notice" role="alert">That link has expired or was already used. Ask for a new one.</p>
      )}
      <LoginForm />
    </main>
  );
}
