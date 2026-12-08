import { Canvas, useFrame } from "@react-three/fiber";
import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Quaternion, Vector3 } from "three";
import { AvatarPlayer, type AvatarHandle } from "../src/AvatarPlayer";
import { ConversationMotion, GESTURES, type ConversationInput } from "../src/conversation";
import { EXPRESSIONS, type ExpressionName } from "../src/expressions";
// The listening clips' face curves live beside the master clips, not in the export folder this page serves.
import listeningFaceUrl from "../../../assets/motion/master/listening.face.json?url";
import { BENCH, BENCH_ORDER, FrameRecorder, useBenchStep, type Sample } from "./bench";
import { Talk } from "./talk";

// Rig test page: turn the forearm, bend the elbow, curl the fingers and cycle the visemes, with
// the rig rules on or off, to see the twist bones and correctives at work on each LOD.
const VISEMES = ["sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "ih", "oh", "ou"];
const FINGERS = ["index", "middle", "ring", "pinky"];
// A fist, knuckle to tip, in degrees (rig_poses.py); curling every joint further puts the tips through the palm.
const FIST = [80, 95, 55];
const X = new Vector3(1, 0, 0);
const Y = new Vector3(0, 1, 0);
// "quarter" sees depth that the front view hides: a gesture reaching forward reads as sideways from the front.
const VIEWS = { body: [0, 1.1, 2.6, 1.05], quarter: [1.5, 1.2, 2.0, 1.05], arm: [0.45, 1.15, 0.9, 1.1], face: [0, 1.56, 0.55, 1.56] } as const;

const IDLES = ["MO-IDLE-01", "MO-IDLE-02", "MO-IDLE-03", "MO-IDLE-04"];
/** Conversation motion without the agent: a made-up voice level, a caller who talks then pauses. */
const TALK_STATES = ["listening", "thinking", "speaking"] as const;
type TalkState = "" | (typeof TALK_STATES)[number];
const QUERY = new URLSearchParams(location.search);

function fakeInput(state: TalkState, seconds: number): ConversationInput {
  if (!state) return { state: null, level: 0, youSpeaking: false };
  // Syllables at 4.5 a second, uneven loudness, a breath every 2.5 s (as test/conversation.test.ts).
  const syllable = Math.floor(seconds * 4.5);
  const loud = 0.04 + 0.12 * ((Math.sin(syllable * 12.9898) * 43758.5453) % 1 + 1) % 1;
  const level = seconds % 2.5 > 2.1 ? 0 : loud * Math.sin(Math.PI * ((seconds * 4.5) % 1)) ** 2;
  return { state, level: state === "speaking" ? level : 0, youSpeaking: state === "listening" && seconds % 5 < 3 };
}

interface Controls {
  roll: number;
  elbow: number;
  curl: number;
  visemes: boolean;
  rules: boolean;
  idle: string;
  blink: boolean;
  talk: TalkState;
}

function Fps({ report }: { report: (fps: number) => void }) {
  const frames = useRef({ count: 0, since: 0 });
  useFrame(({ clock }) => {
    const f = frames.current;
    f.count += 1;
    if (clock.elapsedTime - f.since >= 1) {
      report(Math.round(f.count / (clock.elapsedTime - f.since)));
      f.count = 0;
      f.since = clock.elapsedTime;
    }
  });
  return null;
}

function Camera({ view }: { view: keyof typeof VIEWS }) {
  useFrame(({ camera }) => {
    const [x, y, z, lookY] = VIEWS[view];
    camera.position.set(x, y, z);
    camera.lookAt(view === "quarter" ? 0 : x, lookY, 0);
  });
  return null;
}

function App() {
  const [lod, setLod] = useState(BENCH ? BENCH_ORDER[0] : 1);
  const [view, setView] = useState<keyof typeof VIEWS>(BENCH ? "body" : "arm");
  const [fps, setFps] = useState(0);
  const [info, setInfo] = useState("loading");
  const [controls, setControls] = useState<Controls>({
    roll: 0, elbow: 0, curl: 0, visemes: BENCH, rules: true, idle: IDLES[0], blink: true,
    talk: (QUERY.get("talk") ?? "") as TalkState,
  });
  const live = useRef(controls);
  live.current = controls;
  const rest = useRef(new Map<string, Quaternion>());
  const talk = useRef<Talk | null>(null);
  const motion = useRef(new ConversationMotion());
  const handle = useRef<AvatarHandle | null>(null);
  const [gestureNote, setGestureNote] = useState("");
  const [face, setFace] = useState<{ name: ExpressionName; strength: number }>({
    name: (QUERY.get("face") ?? "neutral") as ExpressionName, strength: Number(QUERY.get("strength") ?? 1),
  });
  useEffect(() => motion.current.setExpression(face.name, face.strength), [face]);
  const [talkStatus, setTalkStatus] = useState("");
  const [talking, setTalking] = useState(false);
  const [leads, setLeads] = useState("");
  const sample = useRef<Sample | null>(null);
  const benchStep = useBenchStep(sample);
  const benchStarted = useRef(new Set<number>());
  const [benchLines, setBenchLines] = useState<string[]>([]);
  const [device, setDevice] = useState("");
  const deviceRef = useRef("");
  deviceRef.current = device;

  const startTalk = async () => {
    const t = new Talk();
    talk.current = t;
    setTalking(true);
    try {
      await t.start(setTalkStatus);
    } catch (error) {
      await t.stop().catch(() => undefined);
      talk.current = null;
      setTalking(false);
      setTalkStatus(`could not connect: ${String(error)}. Try again.`);
    }
  };
  const stopTalk = async () => {
    const t = talk.current;
    talk.current = null;
    setTalking(false);
    await t?.stop();
    setTalkStatus("");
  };

  // Each finished reply: when its viseme chunks arrived against their audio (negative = late).
  useEffect(() => {
    const timer = setInterval(() => {
      const t = talk.current;
      if (!t) return;
      const rows = t.visemes.reports.slice(-6).map((r) => `${r.leads.join(", ")} ms`);
      const latency = t.outputLatencyMs === null ? "" : `audio output latency ${t.outputLatencyMs} ms; `;
      setLeads(`${latency}rejected ${t.rejected}\n${rows.join("\n")}`);
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  const onReady = (avatar: AvatarHandle) => {
    handle.current = avatar;
    rest.current.clear();
    avatar.root.traverse((node) => rest.current.set(node.name, node.quaternion.clone()));
    setInfo(avatar.rig.missing.length ? `rig.json mismatch: ${avatar.rig.missing.join(", ")}` : "loaded, rig rules match the file");
    if (BENCH && !benchStarted.current.has(lod)) {
      benchStarted.current.add(lod);
      setInfo(`measuring LOD${lod}, about 25 s`);
      benchStep(lod, (line) => {
        setBenchLines((lines) => [...lines, line]);
        const next = BENCH_ORDER[BENCH_ORDER.indexOf(lod) + 1];
        // Also to the dev server (renders/bench/results.jsonl), for devices without DevTools.
        fetch("/bench-result", {
          method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ lod, line, device: deviceRef.current, done: next === undefined }),
        }).catch(() => undefined);
        if (next === undefined) setInfo("bench done");
        else setLod(next);
      });
    }
  };

  const onFrame = (avatar: AvatarHandle, seconds: number) => {
    const c = live.current;
    const t = talk.current;
    motion.current.drive(avatar, t ? { state: t.agentState, level: t.level, youSpeaking: t.youSpeaking } : fakeInput(c.talk, seconds), seconds);
    // On top of the idle clip when one plays (the mixer sets the pose each frame); from rest otherwise.
    const turn = (name: string, axis: Vector3, degrees: number) => {
      const bone = avatar.bone(name);
      const base = c.idle ? bone?.quaternion.clone() : rest.current.get(name);
      if (bone && base) bone.quaternion.copy(base).multiply(new Quaternion().setFromAxisAngle(axis, (degrees * Math.PI) / 180));
    };
    for (const side of ["l", "r"]) {
      turn(`hand_${side}`, Y, side === "l" ? c.roll : -c.roll);
      turn(`lowerarm_${side}`, X, c.elbow);
      for (const finger of FINGERS) FIST.forEach((angle, i) => turn(`${finger}_0${i + 1}_${side}`, X, (angle * c.curl) / 100));
      if (!c.rules) turn(`lowerarm_twist_01_${side}`, Y, 0);
    }
    if (talk.current) {
      const w = talk.current.weights();
      VISEMES.forEach((name) => avatar.rig.setKey(name, w[name] ?? 0));
    } else {
      const now = c.visemes ? Math.floor(seconds * 4) % VISEMES.length : -1;
      VISEMES.forEach((name, i) => avatar.rig.setKey(name, i === now ? 1 : 0));
    }
    if (!c.rules) avatar.rig.clearCorrectives();
  };

  const slider = (label: string, key: "roll" | "elbow" | "curl", min: number, max: number, unit = "°") => (
    <label style={{ display: "block" }}>
      {label}: {controls[key]}{unit}
      <input type="range" min={min} max={max} value={controls[key]} style={{ width: "100%" }}
        onChange={(e) => setControls({ ...controls, [key]: Number(e.target.value) })} />
    </label>
  );

  // A phone in portrait gets the controls above the view, not beside it.
  const narrow = window.innerWidth < 700;
  return (
    <div style={{ display: "flex", flexDirection: narrow ? "column" : "row", height: "100vh", fontFamily: "system-ui, sans-serif", fontSize: 14 }}>
      <div style={narrow ? { maxHeight: "40vh", padding: 12, overflow: "auto" } : { width: 260, padding: 16, overflow: "auto" }}>
        <h1 style={{ fontSize: 16, margin: "0 0 12px" }}>AV-01 rig test</h1>
        {/* First in the panel, so the results show on a phone without scrolling. */}
        {BENCH && (
          <pre style={{ fontSize: 12, margin: "0 0 12px", whiteSpace: "pre-wrap" }}>
            {["Phone fps test (each LOD: 3 s to settle, 20 s measured)", info, ...benchLines, device].join("\n")}
          </pre>
        )}
        <p>LOD {[0, 1, 2].map((n) => <button key={n} disabled={n === lod} onClick={() => { setInfo("loading"); setLod(n); }}>{n}</button>)}</p>
        <p>View {(Object.keys(VIEWS) as (keyof typeof VIEWS)[]).map((v) => <button key={v} disabled={v === view} onClick={() => setView(v)}>{v}</button>)}</p>
        <label style={{ display: "block", marginBottom: 8 }}>
          Idle loop{" "}
          <select value={controls.idle} onChange={(e) => setControls({ ...controls, idle: e.target.value })}>
            <option value="">none (rest pose)</option>
            {IDLES.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        {/* A forearm rolls about 90 degrees each way. With the upper arm at the side, the hands
            reach the collar from about 120 degrees of elbow bend (measured in Blender, 2026-11-16);
            the rig has no collision, so the page stops before that. */}
        {slider("Forearm roll (on the hand)", "roll", -90, 90)}
        {slider("Elbow bend", "elbow", 0, 110)}
        {slider("Finger curl, share of a fist", "curl", 0, 100, "%")}
        <label style={{ display: "block" }}>
          <input type="checkbox" checked={controls.rules} onChange={(e) => setControls({ ...controls, rules: e.target.checked })} /> Rig rules on (twist bones and correctives)
        </label>
        <label style={{ display: "block" }}>
          <input type="checkbox" checked={controls.visemes} onChange={(e) => setControls({ ...controls, visemes: e.target.checked })} /> Cycle the 15 visemes
        </label>
        <label style={{ display: "block", margin: "8px 0" }}>
          Conversation{" "}
          <select value={controls.talk} onChange={(e) => setControls({ ...controls, talk: e.target.value as TalkState })}>
            <option value="">off</option>
            {TALK_STATES.map((name) => <option key={name} value={name}>{name}{name === "speaking" ? " (made-up voice)" : name === "listening" ? " (caller pauses every 5 s)" : ""}</option>)}
          </select>
        </label>
        <p style={{ margin: "8px 0 4px" }}>Gestures (M3 placeholders, over the idle loop)</p>
        <p style={{ margin: 0 }}>
          {Object.entries(GESTURES).map(([what, name]) => (
            <button key={name} title={name} onClick={() => setGestureNote(handle.current?.playGesture(name) ? `playing ${name}` : "busy, or no idle loop")}>
              {what}
            </button>
          ))}
        </p>
        <p style={{ margin: "4px 0 8px" }}>{gestureNote}</p>
        <label style={{ display: "block" }}>
          Expression (M4){" "}
          <select value={face.name} onChange={(e) => setFace({ ...face, name: e.target.value as ExpressionName })}>
            {Object.keys(EXPRESSIONS).map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <label style={{ display: "block", marginBottom: 8 }}>
          Strength: {face.strength.toFixed(2)}
          <input type="range" min={0} max={1} step={0.05} value={face.strength} style={{ width: "100%" }}
            onChange={(e) => setFace({ ...face, strength: Number(e.target.value) })} />
        </label>
        <label style={{ display: "block" }}>
          <input type="checkbox" checked={controls.blink} onChange={(e) => setControls({ ...controls, blink: e.target.checked })} /> Blink
        </label>
        <h2 style={{ fontSize: 14, margin: "16px 0 4px" }}>Live lip-sync</h2>
        <p style={{ margin: "0 0 4px" }}>Needs the agent worker running. Use the face view and headphones.</p>
        {talking
          ? <button onClick={stopTalk}>Stop talking</button>
          : <button onClick={startTalk}>Talk to Amara</button>}
        <p>{talkStatus}</p>
        {leads && <pre style={{ fontSize: 12, whiteSpace: "pre-wrap" }}>Viseme lead per reply (negative = late):{"\n"}{leads}</pre>}
        <p>{fps} fps</p>
        <p>{info}</p>
      </div>
      <Canvas style={{ flex: 1, background: "#d9dde3" }} camera={{ fov: 35, near: 0.05, far: 20 }}>
        {/* Key, fill and rim: a strong ambient light flattens the ears and the face. */}
        <ambientLight intensity={0.35} />
        <directionalLight position={[1.8, 2.6, 2.4]} intensity={3.0} />
        <directionalLight position={[-2.2, 1.4, 1.6]} intensity={0.9} />
        <directionalLight position={[0, 2.2, -2.5]} intensity={1.2} />
        <Camera view={view} />
        <Fps report={setFps} />
        {BENCH && <FrameRecorder sample={sample} device={setDevice} />}
        <AvatarPlayer avatarUrl={`/AV-01_Amara_LOD${lod}.glb`} rigUrl="/AV-01.rig.json" motionUrl="/idle.motion.glb" gestureUrl="/gestures.motion.glb"
          listeningUrl="/listening.motion.glb" listeningFaceUrl={listeningFaceUrl}
          clip={controls.idle || undefined} rules={controls.rules} blink={controls.blink} onReady={onReady} onFrame={onFrame} />
      </Canvas>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
