/**
 * The widget's settings, read from its own script tag (FR-DEV-01):
 *
 *   <script src="https://avatars.remwa.tech/widget/v1.js" async
 *     data-session-url="/api/avatar-session"   required: your server route that calls POST /api/v1/sessions
 *     data-name="Amara"                         the avatar's name on the button and captions
 *     data-avatar="AV-01"                       which stock avatar to show
 *     data-mode="floating"                      floating (corner button) or inline (inside data-target)
 *     data-target="#help-avatar"                where an inline widget goes
 *     data-language="en"></script>              language of the captions (en, lg, sw)
 */
export interface WidgetConfig {
  sessionUrl: string;
  name: string;
  avatar: string;
  mode: "floating" | "inline";
  target: string | null;
  language: string;
  /** Where the avatar's files are: /avatars/ on the widget's own site, unless data-assets says otherwise. */
  assets: string;
  /** The platform's API, for asking for a slow avatar again: the site the widget was loaded from. */
  api: string;
}

const AVATAR_ID = /^AV-\d{2}$/;
const LANGUAGE = /^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$/;

export function readConfig(data: Record<string, string | undefined>, scriptSrc: string, page: string): WidgetConfig {
  const sessionUrl = data.sessionUrl?.trim();
  if (!sessionUrl) throw new Error("data-session-url is missing: point it at your server route that calls POST /api/v1/sessions");
  const avatar = (data.avatar ?? "AV-01").trim();
  if (!AVATAR_ID.test(avatar)) throw new Error(`data-avatar "${avatar}" is not an avatar ID like AV-01`);
  const mode = (data.mode ?? "floating").trim();
  if (mode !== "floating" && mode !== "inline") throw new Error(`data-mode must be floating or inline, not "${mode}"`);
  const target = data.target?.trim() || null;
  if (mode === "inline" && !target) throw new Error("an inline widget needs data-target, a CSS selector for where it goes");
  const language = (data.language ?? "en").trim();
  if (!LANGUAGE.test(language)) throw new Error(`data-language "${language}" is not a language code`);
  const name = (data.name ?? "").trim().slice(0, 40) || "the assistant";
  const assets = new URL(data.assets?.trim() || "/avatars/", scriptSrc || page).href;
  return {
    sessionUrl: new URL(sessionUrl, page).href,
    name, avatar, mode, target, language,
    assets: assets.endsWith("/") ? assets : `${assets}/`,
    api: new URL(scriptSrc || page).origin,
  };
}
