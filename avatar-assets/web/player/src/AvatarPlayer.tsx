import { useFrame } from "@react-three/fiber";
import { useEffect, useRef, useState } from "react";
import {
  AnimationMixer, AnimationUtils, LoopOnce, LoopRepeat, type AnimationAction, type AnimationClip, type Bone,
  type KeyframeTrack, type Object3D,
} from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { Blinker } from "./blink";
import type { ListeningFace } from "./listening";
import { RigDriver } from "./RigDriver";
import type { RigRules } from "./rig";

export interface AvatarHandle {
  root: Object3D;
  rig: RigDriver;
  bone(name: string): Bone | undefined;
  /** Clip names from the motion file, empty without one. */
  clips: string[];
  /** Gesture clip names from the gesture file (MO-GES-*), empty without one. */
  gestures: string[];
  /**
   * Play a gesture once on top of the idle clip. Returns false, and plays nothing, while another
   * gesture is running, when no idle clip is playing, or for an unknown name.
   */
  playGesture(name: string): boolean;
  /** Listening clip names (MO-LIS-*, M2), empty without a listening file. */
  listening: string[];
  /** The listening clips' face curves (listening.face.json), or null without one. */
  listeningFace: ListeningFace | null;
  /** Play a listening clip's head turn once over the idle clip; false while another runs or with no idle clip. */
  playListening(name: string): boolean;
}

export interface AvatarPlayerProps {
  /** An avatar LOD from export_web.py (meshopt and WebP). */
  avatarUrl: string;
  /** The <ID>.rig.json written beside it. */
  rigUrl: string;
  /** A motion set from export_motion.py, such as idle.motion.glb. Bone names must match the avatar. */
  motionUrl?: string;
  /**
   * A gesture set from export_motion.py (gestures.motion.glb, M3). Each clip starts and ends in the
   * idle clips' arm pose, so it plays additively over whichever idle loop runs.
   */
  gestureUrl?: string;
  /** The listening set (listening.motion.glb, M2): head turns, played additively like gestures. */
  listeningUrl?: string;
  /** Its face curves (listening.face.json); ConversationMotion plays them in step with the head. */
  listeningFaceUrl?: string;
  /** The clip to loop (MO-IDLE-01 to 04); none leaves the avatar in its rest pose. */
  clip?: string;
  /** Seconds to blend from one clip to the next. */
  fade?: number;
  /** Run the rig rules (twist bones, correctives). On by default; off only to compare. */
  rules?: boolean;
  /** Blink live (blink.ts). On by default. */
  blink?: boolean;
  /** Called once loaded; the avatar is in its rest pose. */
  onReady?: (avatar: AvatarHandle) => void;
  /** Called every frame after the clip and before the rig rules: pose bones and set face keys here. */
  onFrame?: (avatar: AvatarHandle, seconds: number) => void;
}

interface Loaded {
  handle: AvatarHandle;
  mixer: AnimationMixer;
  actions: Map<string, AnimationAction>;
  /** Every bone's rest transform, put back when a clip stops (the mixer leaves the last pose). */
  rest: Map<Bone, Pick<Bone, "position" | "quaternion" | "scale">>;
}

/**
 * Shows one avatar (prompt B4). Each frame: the clip poses the bones, onFrame adds to them, the
 * rig rules set the twist bones and corrective keys from the pose, then the blink layer.
 */
export function AvatarPlayer({
  avatarUrl, rigUrl, motionUrl, gestureUrl, listeningUrl, listeningFaceUrl, clip, fade = 0.4, rules = true, blink = true, onReady, onFrame,
}: AvatarPlayerProps) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const callbacks = useRef({ onReady, onFrame });
  callbacks.current = { onReady, onFrame };
  const playing = useRef<AnimationAction | null>(null);
  const blinker = useRef(new Blinker());

  useEffect(() => {
    let live = true;
    setLoaded(null);
    playing.current = null;
    const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
    const motion: Promise<AnimationClip[]> = motionUrl ? loader.loadAsync(motionUrl).then((g) => g.animations) : Promise.resolve([]);
    // A gesture that fails to load leaves the avatar working without gestures.
    const gestureClips: Promise<AnimationClip[]> = gestureUrl
      ? loader.loadAsync(gestureUrl).then((g) => g.animations).catch((e) => (console.warn("gestures did not load:", e), []))
      : Promise.resolve([]);
    const listeningClips: Promise<AnimationClip[]> = listeningUrl
      ? loader.loadAsync(listeningUrl).then((g) => g.animations).catch((e) => (console.warn("listening clips did not load:", e), []))
      : Promise.resolve([]);
    const listeningFace: Promise<ListeningFace | null> = listeningFaceUrl
      ? fetch(listeningFaceUrl).then((r) => (r.ok ? (r.json() as Promise<ListeningFace>) : null)).catch(() => null)
      : Promise.resolve(null);
    Promise.all([loader.loadAsync(avatarUrl), fetch(rigUrl).then((r) => r.json() as Promise<RigRules>), motion, gestureClips,
      listeningClips, listeningFace]).then(
      ([gltf, rules, clips, gestures, listening, face]) => {
        if (!live) return;
        const bones = new Map<string, Bone>();
        gltf.scene.traverse((node) => {
          if ((node as Bone).isBone) bones.set(node.name, node as Bone);
          node.frustumCulled = false; // a skinned mesh's bounds are its rest pose
        });
        const mixer = new AnimationMixer(gltf.scene);
        const actions = new Map(clips.map((c) => [c.name, mixer.clipAction(c).setLoop(LoopRepeat, Infinity)]));
        const once = (c: AnimationClip) => {
          const action = mixer.clipAction(AnimationUtils.makeClipAdditive(movingTracksOnly(c))).setLoop(LoopOnce, 1);
          action.clampWhenFinished = false;
          return [c.name, action] as const;
        };
        const gestureActions = new Map(gestures.map(once));
        const listeningActions = new Map(listening.map(once));
        const playOnce = (set: Map<string, AnimationAction>, name: string) => {
          const action = set.get(name);
          if (!action || !playing.current) return false;
          if ([...set.values()].some((a) => a.isRunning())) return false;
          action.reset().play();
          return true;
        };
        const handle: AvatarHandle = {
          root: gltf.scene, rig: new RigDriver(gltf.scene, rules), bone: (n) => bones.get(n), clips: clips.map((c) => c.name),
          gestures: [...gestureActions.keys()],
          playGesture: (name) => playOnce(gestureActions, name),
          listening: [...listeningActions.keys()],
          listeningFace: face,
          playListening: (name) => playOnce(listeningActions, name),
        };
        if (handle.rig.missing.length) console.warn("rig.json names things this file lacks:", handle.rig.missing);
        const rest = new Map([...bones.values()].map((b) => [b, { position: b.position.clone(), quaternion: b.quaternion.clone(), scale: b.scale.clone() }]));
        setLoaded({ handle, mixer, actions, rest });
        callbacks.current.onReady?.(handle);
      },
    );
    return () => {
      live = false;
    };
  }, [avatarUrl, rigUrl, motionUrl, gestureUrl, listeningUrl, listeningFaceUrl]);

  useEffect(() => {
    if (!loaded) return;
    const next = clip ? loaded.actions.get(clip) ?? null : null;
    if (clip && !next) console.warn(`no clip ${clip} in ${motionUrl}`);
    const before = playing.current;
    if (next === before) return;
    if (next) {
      next.reset().play();
      if (before) next.crossFadeFrom(before, fade, false);
    } else if (before) {
      loaded.mixer.stopAllAction();
      for (const [bone, rest] of loaded.rest) bone.position.copy(rest.position), bone.quaternion.copy(rest.quaternion), bone.scale.copy(rest.scale);
    }
    playing.current = next;
  }, [loaded, clip, fade, motionUrl]);

  useFrame(({ clock }, delta) => {
    if (!loaded) return;
    const { handle, mixer } = loaded;
    mixer.update(delta);
    callbacks.current.onFrame?.(handle, clock.elapsedTime);
    if (rules) handle.rig.update();
    const lid = blink ? blinker.current.weight(clock.elapsedTime) : 0;
    handle.rig.setKey("eyeBlinkLeft", lid);
    handle.rig.setKey("eyeBlinkRight", lid);
  });

  return loaded ? <primitive object={loaded.handle.root} /> : null;
}

/**
 * The clip without tracks that hold one value throughout. The exporter samples every bone, but a
 * gesture moves an arm or two; the rest would only add zero on top of the idle clip each frame.
 */
function movingTracksOnly(clip: AnimationClip): AnimationClip {
  const moves = (track: KeyframeTrack) => {
    const { values } = track;
    const size = track.getValueSize();
    for (let i = size; i < values.length; i++) if (Math.abs(values[i] - values[i % size]) > 1e-5) return true;
    return false;
  };
  const kept = clip.clone();
  kept.tracks = kept.tracks.filter(moves);
  return kept;
}
