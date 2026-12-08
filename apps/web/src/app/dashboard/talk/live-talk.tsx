"use client";

import { ConversationMotion, DEFAULT_EXPRESSION } from "@avatar/player/conversation";
import { AvatarPlayer, type AvatarHandle } from "@avatar/player/player";
import { type AgentState, type Caption, Talk } from "@avatar/player/talk";
import { Canvas, useFrame } from "@react-three/fiber";
import { useCallback, useEffect, useRef, useState } from "react";
import s from "../../_app/app.module.css";
import { Icon } from "../../_landing/icons";
import { endTalk, retryAgent, startTalk } from "./actions";

// Live talk with a saved persona (FR-RTS-01): the 3D avatar on its idle loop, the agent's voice,
// and mouth shapes from its viseme chunks (VisemeChunk in @avatar/protocol). Browser only. The
// agent says it is an AI at the start (services/agent persona.with_disclosure); this view keeps a
// visible AI label up for the whole call (FR-RTS-11, NFR-CMP-02). The head and chest move with the
// conversation (ConversationMotion: beats while speaking, nods while listening, a glance while
// thinking; FR-RTS-05, with the M2 listening clips), and the arms gesture now and then while it
// speaks (M3 placeholders).

const VISEMES = ["sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "ih", "oh", "ou"];
/** Avatars whose web export is in public/avatars/<spec> (LOD1, rig rules, idle motion). */
const MODELS = new Set(["AV-01"]);
/**
 * The agent runs on LiveKit Cloud (infra/livekit-agent). On the free plan it sleeps when idle and
 * takes 10 to 20 s to wake, on top of the join. If it has not come after AGENT_RETRY_MS, ask for it
 * once more in the same room (a sleeping agent ignored the first dispatch on 2026-12-03 and woke
 * on a later one); after AGENT_WAIT_MS, say it did not come.
 */
const AGENT_RETRY_MS = 25_000;
const AGENT_WAIT_MS = 60_000;

type Phase = "idle" | "connecting" | "waiting" | "retrying" | "talking" | "error";

// Luganda and Swahili run on Sunbird, which neither streams nor answers fast: about 11 to 14 s a
// turn, measured 2026-11-22 (services/agent sunbird.py). Say so while it works.
const SLOW: Record<string, string> = { lg: "Luganda", sw: "Swahili" };
const CAPTION_LINES = 4;

function Framing() {
  useFrame(({ camera }) => {
    camera.position.set(0, 1.4, 1.9);
    camera.lookAt(0, 1.3, 0);
  });
  return null;
}

export function LiveTalk({ personaId, spec, name, language = "en" }: {
  personaId: string; spec: string | null; name: string; language?: string;
}) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [agent, setAgent] = useState<AgentState | null>(null);
  const [captions, setCaptions] = useState<(Caption & { key: number })[]>([]);
  const [message, setMessage] = useState("");
  const talk = useRef<Talk | null>(null);
  const session = useRef<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const retry = useRef<ReturnType<typeof setTimeout> | null>(null);
  const model = spec && MODELS.has(spec) ? `/avatars/${spec}` : null;

  const stop = useCallback(async (next: Phase = "idle", text = "") => {
    if (timer.current) clearTimeout(timer.current);
    if (retry.current) clearTimeout(retry.current);
    const t = talk.current, id = session.current;
    talk.current = session.current = null;
    setPhase(next);
    setMessage(text);
    setAgent(null);
    await t?.stop().catch(() => undefined);
    if (id) await endTalk(id).catch(() => undefined);
  }, []);

  useEffect(() => () => { void stop(); }, [stop]);

  async function start() {
    setPhase("connecting");
    setMessage("");
    setCaptions([]);
    const t = new Talk();
    talk.current = t;
    t.onAgentState = (state) => { if (talk.current === t) setAgent(state); };
    t.onCaption = (c) => {
      if (talk.current === t) setCaptions((xs) => [...xs, { ...c, key: performance.now() }].slice(-CAPTION_LINES));
    };
    // The agent's audio can arrive before start() returns (the microphone is enabled last), so
    // remember it: otherwise the join timer below starts afterwards and ends a working call
    // ("did not join" 45 s in, found on avatars.remwa.tech 2026-11-24).
    let joined = false;
    t.onAgentAudio = () => {
      joined = true;
      if (timer.current) clearTimeout(timer.current);
      if (retry.current) clearTimeout(retry.current);
      setPhase("talking");
    };
    try {
      await t.start(() => undefined, async () => {
        const r = await startTalk(personaId);
        if (!r.ok) throw new Error(r.error);
        session.current = r.sessionId;
        return { url: r.url, token: r.token, room: r.room };
      });
      if (talk.current !== t || joined) return;
      setPhase("waiting");
      retry.current = setTimeout(() => {
        const id = session.current;
        if (talk.current !== t || !id) return;
        setPhase("retrying");
        void retryAgent(id).catch(() => false);
      }, AGENT_RETRY_MS);
      timer.current = setTimeout(() => {
        if (talk.current === t) {
          void stop("error", `${name} did not join. Try again in a minute; if it keeps happening, the pilot's monthly talk minutes may be used up.`);
        }
      }, AGENT_WAIT_MS);
    } catch (e) {
      const text = e instanceof Error && e.message ? e.message : "Live talk could not start.";
      const mic = /permission|notallowed|denied/i.test(text);
      await stop("error", mic ? "Allow the microphone to talk, then try again." : text);
    }
  }

  const motion = useRef(new ConversationMotion(Math.random, { expression: DEFAULT_EXPRESSION }));
  const onFrame = useCallback((avatar: AvatarHandle, seconds: number) => {
    const t = talk.current;
    const w = t?.weights() ?? {};
    for (const v of VISEMES) avatar.rig.setKey(v, w[v] ?? 0);
    motion.current.drive(avatar, { state: t?.agentState ?? null, level: t?.level ?? 0, youSpeaking: t?.youSpeaking ?? false }, seconds);
  }, []);

  const busy = phase === "connecting" || phase === "waiting" || phase === "retrying";
  const status = {
    idle: "Press start, then speak. It answers out loud.",
    connecting: "Connecting…",
    waiting: `Waiting for ${name} to join. The first call after a quiet spell can take up to half a minute.`,
    retrying: `${name} is slow to join, so we asked again. Give it another half minute.`,
    talking: agent === "thinking"
      ? (SLOW[language] ? `Thinking. Replies in ${SLOW[language]} take about 10 seconds for now.` : "Thinking…")
      : agent === "speaking" ? `${name || "It"} is speaking.` : "Live. Speak when you are ready.",
    error: message,
  }[phase];

  return (
    <div className={s.card} style={{ display: "grid", gap: "0.875rem", padding: "1rem" }}>
      <div className={s.sand} style={{ position: "relative", height: "min(26rem, 52vh)", borderRadius: 18, overflow: "hidden" }}>
        {model ? (
          <Canvas camera={{ fov: 30, near: 0.05, far: 20 }} dpr={[1, 2]} gl={{ alpha: true }} aria-label={`${name}, 3D avatar`}>
            <ambientLight intensity={0.35} />
            <directionalLight position={[1.8, 2.6, 2.4]} intensity={3.0} />
            <directionalLight position={[-2.2, 1.4, 1.6]} intensity={0.9} />
            <directionalLight position={[0, 2.2, -2.5]} intensity={1.2} />
            <Framing />
            <AvatarPlayer avatarUrl={`${model}/lod1.glb`} rigUrl={`${model}/rig.json`} motionUrl={`${model}/idle.motion.glb`}
              gestureUrl={`${model}/gestures.motion.glb`}
              listeningUrl={`${model}/listening.motion.glb`} listeningFaceUrl={`${model}/listening.face.json`}
              clip="MO-IDLE-01" onFrame={onFrame} />
          </Canvas>
        ) : (
          <p className={s.muted} style={{ position: "absolute", inset: "auto 1rem 1rem", margin: 0 }}>
            The 3D model for this avatar is not published yet.
          </p>
        )}
        {/* FR-RTS-11: a persistent AI label, shown whether or not a call is running. */}
        <span style={{ position: "absolute", right: "0.75rem", top: "0.75rem", padding: "0.25rem 0.5rem", borderRadius: 6,
          background: "var(--surface)", border: "1px solid var(--line)", fontSize: "0.8125rem", fontWeight: 700, color: "var(--ink)" }}>
          AI avatar, not a person
        </span>
        {phase === "talking" && (
          <span className={s.pill} style={{ position: "absolute", left: "0.75rem", top: "0.75rem" }}>
            <span className={s.liveDot} aria-hidden="true" />Live
          </span>
        )}
      </div>
      <p role="status" className={phase === "error" ? s.error : s.muted} style={{ margin: 0 }}>{status}</p>
      {captions.length > 0 && (
        <ol aria-label="Captions" style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "0.25rem", fontSize: "0.9375rem" }}>
          {captions.map((c) => (
            <li key={c.key} lang={language}>
              <span className={s.muted} style={{ fontWeight: 700 }}>{c.from === "you" ? "You" : `${name || "Avatar"} (AI)`}: </span>{c.text}
            </li>
          ))}
        </ol>
      )}
      <div style={{ display: "flex", gap: "0.5rem" }}>
        {phase === "talking" || busy
          ? <button type="button" className={`${s.btn} ${s.secondary}`} onClick={() => void stop()}>End</button>
          : <button type="button" className={`${s.btn} ${s.primary}`} onClick={() => void start()} disabled={!model}>
              <Icon name="mic" size={16} />{phase === "error" ? "Try again" : "Start talking"}
            </button>}
      </div>
    </div>
  );
}
