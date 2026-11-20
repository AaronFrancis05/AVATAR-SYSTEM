// Session cookie settings shared by server code and the proxy. Only the server reads the
// Supabase session (there is no browser client), so the cookies are HttpOnly: a script injected
// into a page cannot read the tokens. SameSite=Lax stops them riding on cross-site POSTs.
export const AUTH_COOKIE_OPTIONS = {
  path: "/",
  sameSite: "lax" as const,
  httpOnly: true,
  secure: process.env.NODE_ENV === "production",
};
