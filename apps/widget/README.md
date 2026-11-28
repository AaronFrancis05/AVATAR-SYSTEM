# Embed widget

A live 3D avatar on any web page with one script tag (FR-DEV-01). Floating (a button in the corner)
or inline (inside an element you choose). It has a microphone button, a captions toggle, an
end-call button and an "AI avatar, not a person" label that is always on screen.

## Install

1. Add a route on **your** server that calls `POST https://avatars.remwa.tech/api/v1/sessions` with
   your API key and returns the JSON response. The key never goes to the browser.

   ```js
   // e.g. Next.js: app/api/avatar-session/route.js
   export async function POST() {
     const r = await fetch("https://avatars.remwa.tech/api/v1/sessions", {
       method: "POST",
       headers: { authorization: `Bearer ${process.env.AVATAR_API_KEY}`, "content-type": "application/json" },
       body: JSON.stringify({ persona_id: "<your persona ID>", mode: "3d" }),
     });
     return new Response(await r.text(), { status: r.status, headers: { "content-type": "application/json" } });
   }
   ```

2. Add the script tag:

   ```html
   <script src="https://avatars.remwa.tech/widget/v1.js" async
     data-session-url="/api/avatar-session" data-name="Amara"></script>
   ```

| Attribute | Default | |
|---|---|---|
| `data-session-url` | required | Your route from step 1, called with POST |
| `data-name` | "the assistant" | Shown on the button, panel and captions |
| `data-avatar` | `AV-01` | Stock avatar ID |
| `data-mode` | `floating` | `floating` or `inline` |
| `data-target` | | CSS selector for an inline widget |
| `data-language` | `en` | Caption language (`en`, `lg`, `sw`) |

When the organisation's monthly minutes are used up, your route gets HTTP 402 from the API and the
widget says so.

## Develop

`pnpm build` writes `apps/web/public/widget/v1.js` (the web app's `prebuild` runs it). `pnpm dev`
serves `demo/` on http://127.0.0.1:5180 with a `/session` route that stands in for a customer's
server (this machine only; set `WIDGET_DEMO_PERSONA` to a persona ID).
