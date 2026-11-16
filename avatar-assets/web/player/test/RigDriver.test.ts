import { Bone, BufferGeometry, Mesh, Object3D, Quaternion, Vector3 } from "three";
import { describe, expect, it } from "vitest";
import { RigDriver } from "../src/RigDriver";
import type { RigRules } from "../src/rig";

const rules: RigRules = {
  id: "T",
  humanoid: {},
  meshes: ["Body"],
  correctives: [{ key: "corr_elbow_bend_l", bone: "lowerarm_l", reading: "swing_x", sign: 1, start: 0.9, full: 1.57 }],
  twist_bones: [{ bone: "lowerarm_twist_01_l", source: "hand_l", axis: "Y", share: 0.5 }],
};

function avatar() {
  const root = new Object3D();
  const bones = Object.fromEntries(["lowerarm_l", "lowerarm_twist_01_l", "hand_l"].map((name) => {
    const bone = new Bone();
    bone.name = name;
    return [name, bone];
  }));
  // A rest rotation that is not identity, as on a real skeleton.
  bones.lowerarm_twist_01_l.quaternion.setFromAxisAngle(new Vector3(0, 0, 1), 0.3);
  bones.hand_l.quaternion.setFromAxisAngle(new Vector3(1, 0, 0), 0.2);
  root.add(bones.lowerarm_l);
  bones.lowerarm_l.add(bones.lowerarm_twist_01_l, bones.hand_l);
  const mesh = new Mesh(new BufferGeometry());
  mesh.name = "Body";
  mesh.morphTargetDictionary = { corr_elbow_bend_l: 0, aa: 1 };
  mesh.morphTargetInfluences = [0, 0];
  root.add(mesh);
  return { root, bones, mesh };
}

describe("RigDriver", () => {
  it("finds everything the rules name", () => {
    expect(new RigDriver(avatar().root, rules).missing).toEqual([]);
  });

  it("reports what a file lacks", () => {
    const { root, mesh } = avatar();
    mesh.morphTargetDictionary = { aa: 0 };
    expect(new RigDriver(root, rules).missing).toEqual(["corr_elbow_bend_l"]);
  });

  it("leaves the rest pose alone", () => {
    const { root, bones, mesh } = avatar();
    const before = bones.lowerarm_twist_01_l.quaternion.clone();
    new RigDriver(root, rules).update();
    expect(bones.lowerarm_twist_01_l.quaternion.angleTo(before)).toBeCloseTo(0, 6);
    expect(mesh.morphTargetInfluences![0]).toBe(0);
  });

  it("turns the twist bone by half the hand's roll, from its own rest", () => {
    const { root, bones } = avatar();
    const driver = new RigDriver(root, rules);
    const rest = bones.lowerarm_twist_01_l.quaternion.clone();
    bones.hand_l.quaternion.multiply(new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), Math.PI / 2));
    driver.update();
    const expected = rest.clone().multiply(new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), Math.PI / 4));
    expect(bones.lowerarm_twist_01_l.quaternion.angleTo(expected)).toBeCloseTo(0, 6);
  });

  it("drives the elbow key from the bend and sets face keys by name", () => {
    const { root, bones, mesh } = avatar();
    const driver = new RigDriver(root, rules);
    bones.lowerarm_l.quaternion.setFromAxisAngle(new Vector3(1, 0, 0), 1.57);
    driver.update();
    driver.setKey("aa", 0.7);
    expect(mesh.morphTargetInfluences![0]).toBeCloseTo(1, 4);
    expect(mesh.morphTargetInfluences![1]).toBeCloseTo(0.7, 6);
  });
});
