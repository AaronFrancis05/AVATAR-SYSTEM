import { useFrame } from "@react-three/fiber";
import { useEffect, useRef, useState } from "react";
import type { Bone, Object3D } from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { RigDriver } from "./RigDriver";
import type { RigRules } from "./rig";

export interface AvatarHandle {
  root: Object3D;
  rig: RigDriver;
  bone(name: string): Bone | undefined;
}

export interface AvatarPlayerProps {
  /** An avatar LOD from export_web.py (meshopt and WebP). */
  avatarUrl: string;
  /** The <ID>.rig.json written beside it. */
  rigUrl: string;
  /** Run the rig rules (twist bones, correctives). On by default; off only to compare. */
  rules?: boolean;
  /** Called once loaded; the avatar is in its rest pose. */
  onReady?: (avatar: AvatarHandle) => void;
  /** Called every frame before the rig rules run: pose bones and set face keys here. */
  onFrame?: (avatar: AvatarHandle, seconds: number) => void;
}

/** Shows one avatar and runs its rig rules each frame (prompt B4, first part: no motion set yet). */
export function AvatarPlayer({ avatarUrl, rigUrl, rules = true, onReady, onFrame }: AvatarPlayerProps) {
  const [avatar, setAvatar] = useState<AvatarHandle | null>(null);
  const callbacks = useRef({ onReady, onFrame });
  callbacks.current = { onReady, onFrame };

  useEffect(() => {
    let live = true;
    setAvatar(null);
    const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
    Promise.all([loader.loadAsync(avatarUrl), fetch(rigUrl).then((r) => r.json() as Promise<RigRules>)]).then(
      ([gltf, rules]) => {
        if (!live) return;
        const bones = new Map<string, Bone>();
        gltf.scene.traverse((node) => {
          if ((node as Bone).isBone) bones.set(node.name, node as Bone);
          node.frustumCulled = false; // a skinned mesh's bounds are its rest pose
        });
        const handle: AvatarHandle = { root: gltf.scene, rig: new RigDriver(gltf.scene, rules), bone: (n) => bones.get(n) };
        if (handle.rig.missing.length) console.warn("rig.json names things this file lacks:", handle.rig.missing);
        setAvatar(handle);
        callbacks.current.onReady?.(handle);
      },
    );
    return () => {
      live = false;
    };
  }, [avatarUrl, rigUrl]);

  useFrame(({ clock }) => {
    if (!avatar) return;
    callbacks.current.onFrame?.(avatar, clock.elapsedTime);
    if (rules) avatar.rig.update();
  });

  return avatar ? <primitive object={avatar.root} /> : null;
}
