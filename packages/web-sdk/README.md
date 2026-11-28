# Web SDK

Join a live avatar session from your own UI (FR-DEV-01). Served as an ES module at
`https://avatars.remwa.tech/sdk/v1.js`.

```html
<button id="talk">Talk</button>
<script type="module">
  import { AvatarSession } from "https://avatars.remwa.tech/sdk/v1.js";
  const session = new AvatarSession({ sessionUrl: "/api/avatar-session" }); // your server route, see apps/widget
  session.on("phase", (p) => console.log(p));          // connecting, waiting, live, ended
  session.on("state", (s) => console.log(s));          // listening, thinking, speaking
  session.on("caption", (c) => console.log(c.from, c.text));
  session.on("ended", (e) => console.log(e.reason, e.error));
  document.querySelector("#talk").onclick = () => session.start(); // browsers start audio on a click
</script>
```

`setMicrophone(false)` mutes without ending the call, `end()` ends it, and `weights()` gives the
mouth shapes (viseme name to 0-1) for driving a 3D avatar each frame. The avatar says it is an AI at
the start of every call; keep a visible AI label on screen too (FR-RTS-11).
