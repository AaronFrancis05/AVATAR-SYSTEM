/**
 * The embed widget (FR-DEV-01, SRS 3.1): a floating or inline avatar with a microphone button, a
 * captions toggle, an AI disclosure label that never goes away (FR-RTS-11) and an end-call button.
 * It lives in a shadow root, so the host page's styles cannot reach in and ours cannot leak out.
 * WCAG 2.2 AA (NFR-ACC-01): every control is a real button with a name, 44 px targets, a visible
 * focus ring, text contrast of at least 4.5:1, status and captions announced politely, Escape
 * closes the floating panel and focus goes back to its button, and the avatar holds still for
 * people who ask for reduced motion.
 */
import { ConversationMotion, DEFAULT_EXPRESSION } from "@avatar/player/conversation";
import { AvatarPlayer, type AvatarHandle } from "@avatar/player/player";
import { type AgentState, AvatarSession, type Caption, type Phase } from "@avatar/web-sdk";
import { Canvas, useFrame } from "@react-three/fiber";
import { StrictMode, useCallback, useEffect, useId, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { readConfig, type WidgetConfig } from "./config";
import { CSS } from "./styles";

const VISEMES = ["sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "ih", "oh", "ou"];
const CAPTION_LINES = 3;
/**
 * The hosted agent sleeps when idle and takes 10 to 20 s to wake (infra/livekit-agent). The SDK
 * asks for it again after 25 s (AGENT_RETRY_MS); after this long, say it did not come.
 */
const AGENT_WAIT_MS = 60_000;

function Framing() {
  useFrame(({ camera }) => {
    camera.position.set(0, 1.42, 1.75);
    camera.lookAt(0, 1.36, 0);
  });
  return null;
}

function reducedMotion(): boolean {
  return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function Widget({ config }: { config: WidgetConfig }) {
  const floating = config.mode === "floating";
  const [open, setOpen] = useState(!floating);
  const [phase, setPhase] = useState<Phase>("idle");
  const [agent, setAgent] = useState<AgentState | null>(null);
  const [captions, setCaptions] = useState<(Caption & { key: number })[]>([]);
  const [showCaptions, setShowCaptions] = useState(true);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState("");
  const session = useRef<AvatarSession | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const firstControl = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  const still = useRef(reducedMotion()).current;
  const base = `${config.assets}${config.avatar}`;

  const end = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    const s = session.current;
    session.current = null;
    await s?.end();
  }, []);

  useEffect(() => () => { void end(); }, [end]);

  async function start() {
    setError("");
    setCaptions([]);
    setMuted(false);
    const s = new AvatarSession({ sessionUrl: config.sessionUrl, fetchInit: { credentials: "same-origin" }, apiBase: config.api });
    session.current = s;
    s.on("phase", (p) => {
      if (session.current !== s && p !== "ended") return;
      setPhase(p);
      if (p === "live" && timer.current) clearTimeout(timer.current);
    });
    s.on("state", (x) => { if (session.current === s) setAgent(x); });
    s.on("caption", (c) => {
      if (session.current === s) setCaptions((xs) => [...xs, { ...c, key: performance.now() }].slice(-CAPTION_LINES));
    });
    s.on("ended", (e) => {
      setAgent(null);
      if (e.error) setError(e.error);
      else if (e.reason === "disconnected") setError("The call ended.");
      if (session.current === s) session.current = null;
    });
    try {
      await s.start();
      if (session.current === s && s.phase === "waiting") {
        timer.current = setTimeout(() => {
          if (session.current === s && (s.phase === "waiting" || s.phase === "retrying")) {
            void end().then(() => setError(`${config.name} did not join. Try again in a minute.`));
          }
        }, AGENT_WAIT_MS);
      }
    } catch {
      // the "ended" event carries the reason
    }
  }

  async function toggleMic() {
    const s = session.current;
    if (!s) return;
    await s.setMicrophone(muted);
    setMuted(!muted);
  }

  function close() {
    void end();
    setOpen(false);
    queueMicrotask(() => launcher.current?.focus());
  }

  useEffect(() => {
    if (open && floating) firstControl.current?.focus();
  }, [open, floating]);

  // Head and chest motion with the conversation; none for people who asked for reduced motion.
  const motion = useRef(new ConversationMotion(Math.random, { expression: DEFAULT_EXPRESSION }));
  const onFrame = useCallback((avatar: AvatarHandle, seconds: number) => {
    const w = session.current?.weights() ?? {};
    for (const v of VISEMES) avatar.rig.setKey(v, w[v] ?? 0);
    if (!still) motion.current.drive(avatar, session.current?.motion() ?? { state: null, level: 0, youSpeaking: false }, seconds);
  }, [still]);

  const calling = phase === "connecting" || phase === "waiting" || phase === "retrying" || phase === "live";
  const status = error || {
    idle: `Press Start, then speak to ${config.name}. It answers out loud.`,
    connecting: "Connecting.",
    waiting: `Waiting for ${config.name} to join. This can take up to half a minute.`,
    retrying: `${config.name} is slow to join, so we asked again. Give it another half minute.`,
    live: agent === "thinking" ? "Thinking." : agent === "speaking" ? `${config.name} is speaking.`
      : muted ? "Your microphone is off." : "Live. Speak when you are ready.",
    ended: "The call ended.",
  }[phase];

  if (floating && !open) {
    return (
      <button ref={launcher} type="button" className="launcher" aria-expanded="false" aria-controls={panelId}
        onClick={() => setOpen(true)}>
        <span className="dot" aria-hidden="true" />Talk to {config.name}
      </button>
    );
  }

  return (
    <section id={panelId} className={floating ? "panel floating" : "panel"} aria-label={`${config.name}, AI avatar`}
      onKeyDown={(e) => { if (floating && e.key === "Escape") close(); }}>
      <header>
        <span className="name">{config.name}</span>
        {floating && (
          <button type="button" className="icon" onClick={close} aria-label="Close">
            <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 5l10 10M15 5L5 15" /></svg>
          </button>
        )}
      </header>
      <div className="stage">
        <Canvas camera={{ fov: 30, near: 0.05, far: 20 }} dpr={[1, 2]} gl={{ alpha: true }} aria-hidden="true">
          <ambientLight intensity={0.35} />
          <directionalLight position={[1.8, 2.6, 2.4]} intensity={3.0} />
          <directionalLight position={[-2.2, 1.4, 1.6]} intensity={0.9} />
          <directionalLight position={[0, 2.2, -2.5]} intensity={1.2} />
          <Framing />
          <AvatarPlayer avatarUrl={`${base}/lod1.glb`} rigUrl={`${base}/rig.json`} motionUrl={`${base}/idle.motion.glb`}
            gestureUrl={still ? undefined : `${base}/gestures.motion.glb`}
            listeningUrl={still ? undefined : `${base}/listening.motion.glb`}
            listeningFaceUrl={still ? undefined : `${base}/listening.face.json`}
            clip={still ? undefined : "MO-IDLE-01"} blink={!still} onFrame={onFrame} />
        </Canvas>
        {/* FR-RTS-11, NFR-CMP-02: always on screen, during and outside a call. */}
        <span className="ai">AI avatar, not a person</span>
        {phase === "live" && <span className="live"><span className="dot" aria-hidden="true" />Live</span>}
      </div>
      <p className={error ? "status error" : "status"} role="status">{status}</p>
      {showCaptions && captions.length > 0 && (
        <ol className="captions" aria-label="Captions" lang={config.language}>
          {captions.map((c) => (
            <li key={c.key}><b>{c.from === "you" ? "You" : `${config.name} (AI)`}: </b>{c.text}</li>
          ))}
        </ol>
      )}
      <div className="controls">
        {calling ? (
          <>
            <button ref={firstControl} type="button" className="secondary" onClick={() => void toggleMic()}
              aria-pressed={muted} disabled={phase === "connecting"}>
              {muted ? "Unmute" : "Mute"}
            </button>
            <button type="button" className="secondary" aria-pressed={showCaptions}
              onClick={() => setShowCaptions(!showCaptions)}>Captions</button>
            <button type="button" className="danger" onClick={() => void end()}>End call</button>
          </>
        ) : (
          <>
            <button ref={firstControl} type="button" className="primary" onClick={() => void start()}>
              {phase === "ended" || error ? "Start again" : "Start"}
            </button>
            <button type="button" className="secondary" aria-pressed={showCaptions}
              onClick={() => setShowCaptions(!showCaptions)}>Captions</button>
          </>
        )}
      </div>
    </section>
  );
}

/** Mounts one widget for one script tag. Exported for tests and for pages that add it by hand. */
export function mount(config: WidgetConfig, doc: Document = document): HTMLElement {
  let host: HTMLElement;
  if (config.mode === "inline") {
    const target = doc.querySelector<HTMLElement>(config.target!);
    if (!target) throw new Error(`data-target "${config.target}" matches nothing on this page`);
    host = doc.createElement("div");
    target.appendChild(host);
  } else {
    host = doc.createElement("div");
    host.setAttribute("data-avatar-widget", "");
    host.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483000;";
    doc.body.appendChild(host);
  }
  const shadow = host.attachShadow({ mode: "open" });
  const style = doc.createElement("style");
  style.textContent = CSS;
  shadow.appendChild(style);
  const root = doc.createElement("div");
  root.className = "root";
  shadow.appendChild(root);
  createRoot(root).render(<StrictMode><Widget config={config} /></StrictMode>);
  return host;
}

// Runs once, from the script tag that loaded it.
const script = document.currentScript as HTMLScriptElement | null;
if (script) {
  const go = () => {
    try {
      mount(readConfig({ ...script.dataset }, script.src, location.href));
    } catch (error) {
      console.error(`[avatar widget] ${error instanceof Error ? error.message : String(error)}`);
    }
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", go, { once: true });
  else go();
}
