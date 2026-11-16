import type { Bone, Mesh, Object3D } from "three";
import { correctiveWeight, fromRest, multiply, twistRotation, type Quat, type RigRules } from "./rig";

type Skinned = Mesh & { morphTargetDictionary?: Record<string, number>; morphTargetInfluences?: number[] };

const quat = (bone: Bone): Quat => [bone.quaternion.x, bone.quaternion.y, bone.quaternion.z, bone.quaternion.w];

/**
 * Runs an avatar's rig rules every frame (B4): sets the pose-corrective shape keys from the
 * joint angles and turns the twist bones. Create it once the avatar is loaded and still in its
 * rest pose, then call update() after the animation has posed the bones.
 */
export class RigDriver {
  private readonly bones = new Map<string, Bone>();
  private readonly rest = new Map<string, Quat>();
  private readonly meshes: Skinned[] = [];
  /** Rule keys or bones the file does not have; empty on a matching export. */
  readonly missing: string[] = [];

  constructor(root: Object3D, private readonly rules: RigRules) {
    root.traverse((node) => {
      if ((node as Bone).isBone) {
        this.bones.set(node.name, node as Bone);
        this.rest.set(node.name, quat(node as Bone));
      }
      const mesh = node as Skinned;
      if (mesh.isMesh && mesh.morphTargetDictionary) this.meshes.push(mesh);
    });
    for (const rule of rules.correctives) {
      if (!this.bones.has(rule.bone)) this.missing.push(rule.bone);
      if (!this.meshes.some((m) => rule.key in m.morphTargetDictionary!)) this.missing.push(rule.key);
    }
    for (const rule of rules.twist_bones)
      for (const name of [rule.bone, rule.source]) if (!this.bones.has(name)) this.missing.push(name);
  }

  private fromRest(name: string): Quat | undefined {
    const bone = this.bones.get(name);
    return bone && fromRest(this.rest.get(name)!, quat(bone));
  }

  /** Set a shape key by name on every mesh that has it (face shapes, visemes). */
  setKey(name: string, weight: number): void {
    for (const mesh of this.meshes) {
      const index = mesh.morphTargetDictionary![name];
      if (index !== undefined) mesh.morphTargetInfluences![index] = weight;
    }
  }

  /** Switch every corrective key off (for comparing with the rules off). */
  clearCorrectives(): void {
    for (const rule of this.rules.correctives) this.setKey(rule.key, 0);
  }

  update(): void {
    for (const rule of this.rules.twist_bones) {
      const source = this.fromRest(rule.source);
      const bone = this.bones.get(rule.bone);
      if (!source || !bone) continue;
      const [x, y, z, w] = multiply(this.rest.get(rule.bone)!, twistRotation(rule, source));
      bone.quaternion.set(x, y, z, w);
    }
    for (const rule of this.rules.correctives) {
      const rotation = this.fromRest(rule.bone);
      if (rotation) this.setKey(rule.key, correctiveWeight(rule, rotation));
    }
  }
}
