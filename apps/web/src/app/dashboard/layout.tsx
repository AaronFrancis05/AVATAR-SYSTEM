import type { ReactNode } from "react";
import { requireUser } from "@/server/session";

export default async function DashboardLayout({ children }: { children: ReactNode }) {
  const { who } = await requireUser();
  return (
    <>
      <header className="bar">
        <span className="wordmark">Avatar Platform</span>
        <nav aria-label="Dashboard">
          <a href="/dashboard/keys" aria-current="page">API keys</a>
        </nav>
        <form action="/auth/signout" method="post" className="who">
          <span>{who.email}</span>
          <button type="submit" className="quiet">Sign out</button>
        </form>
      </header>
      {children}
    </>
  );
}
