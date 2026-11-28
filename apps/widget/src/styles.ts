// Widget styles, inside its shadow root. Colours follow the web app's tokens (apps/web globals.css):
// ink #14181f on white (17.6:1), soft ink #4a5260 (8.0:1), blue #1f4fd8 with white text (6.6:1),
// red #b42318 with white (6.5:1). No gradients. Targets are 44 px; focus rings are 3 px.
export const CSS = `
:host { all: initial; }
/* Inherited properties still reach the host from page rules such as "* { letter-spacing: 2px }",
   which beat :host; resetting the root cuts them off for everything inside. */
.root { all: initial; display: block; font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color: #14181f; text-align: left; }
.root * { letter-spacing: normal; word-spacing: normal; text-transform: none; }
*, *::before, *::after { box-sizing: border-box; }
button { font: inherit; min-height: 44px; min-width: 44px; border-radius: 4px; cursor: pointer;
  padding: 0 16px; font-weight: 600; border: 1px solid transparent; }
button:focus-visible { outline: 3px solid #1f4fd8; outline-offset: 2px; }
button:disabled { cursor: not-allowed; opacity: 0.6; }
.primary { background: #1f4fd8; color: #fff; }
.secondary { background: #fff; color: #14181f; border-color: #8a929e; }
.secondary[aria-pressed="true"] { background: #e8eefc; border-color: #1f4fd8; }
.danger { background: #b42318; color: #fff; }
.launcher { display: inline-flex; align-items: center; gap: 10px; background: #1f4fd8; color: #fff;
  box-shadow: 0 2px 10px rgba(20, 24, 31, 0.2); }
.dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; display: inline-block; }
.panel { background: #fff; border: 1px solid #d5dade; border-radius: 8px; padding: 12px; display: grid; gap: 10px;
  width: 100%; max-width: 420px; }
.panel.floating { width: min(360px, calc(100vw - 32px)); box-shadow: 0 6px 24px rgba(20, 24, 31, 0.18);
  max-height: calc(100vh - 32px); overflow: auto; }
header { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.name { font-weight: 700; font-size: 16px; }
.icon { background: #fff; color: #14181f; padding: 0; display: inline-grid; place-items: center; }
.icon svg { width: 20px; height: 20px; stroke: currentColor; stroke-width: 2; fill: none; stroke-linecap: round; }
.stage { position: relative; height: 260px; border-radius: 6px; overflow: hidden; background: #f2f4f5; }
.stage canvas { display: block; }
.ai { position: absolute; right: 8px; top: 8px; padding: 3px 8px; border-radius: 4px; background: #fff;
  border: 1px solid #d5dade; font-size: 13px; font-weight: 700; color: #14181f; }
.live { position: absolute; left: 8px; top: 8px; padding: 3px 8px; border-radius: 4px; background: #fff;
  border: 1px solid #d5dade; font-size: 13px; font-weight: 700; color: #b42318; display: inline-flex; gap: 6px;
  align-items: center; }
.status { margin: 0; color: #4a5260; }
.status.error { color: #b42318; font-weight: 600; }
.captions { list-style: none; margin: 0; padding: 8px 10px; background: #f2f4f5; border-radius: 6px; display: grid;
  gap: 4px; font-size: 15px; }
.captions b { color: #4a5260; }
.controls { display: flex; flex-wrap: wrap; gap: 8px; }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }
`;
