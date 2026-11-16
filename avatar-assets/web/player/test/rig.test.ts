import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { correctiveWeight, swingTwistY, twistRotation, type Quat, type RigRules } from "../src/rig";

interface Fixture {
  rules: RigRules;
  poses: Record<string, { rotations: Record<string, Quat>; weights: Record<string, number> }>;
}

// Written by scripts/blender/avatars/rig_fixture.py: Blender's own driver values.
const fixture: Fixture = JSON.parse(
  readFileSync(fileURLToPath(new URL("./fixtures/AV-01.rig-fixture.json", import.meta.url)), "utf8"),
);

describe("corrective weights match Blender's drivers", () => {
  for (const [pose, { rotations, weights }] of Object.entries(fixture.poses)) {
    it(pose, () => {
      for (const rule of fixture.rules.correctives) {
        expect(correctiveWeight(rule, rotations[rule.bone]), rule.key).toBeCloseTo(weights[rule.key], 3);
      }
    });
  }

  it("the fixture exercises the keys", () => {
    const live = new Set<string>();
    for (const { weights } of Object.values(fixture.poses))
      for (const [key, weight] of Object.entries(weights)) if (weight > 0.05) live.add(key);
    expect(live.size).toBeGreaterThan(10);
  });
});

describe("swing and twist", () => {
  it("a pure roll about Y is all twist", () => {
    const half = Math.PI / 4;
    const { twist, swingAngle } = swingTwistY([0, Math.sin(half), 0, Math.cos(half)]);
    expect(twist).toBeCloseTo(Math.PI / 2, 6);
    expect(swingAngle).toBeCloseTo(0, 6);
  });

  it("a pure bend about X is all swing", () => {
    const half = 0.6;
    const { twist, swing } = swingTwistY([Math.sin(half), 0, 0, Math.cos(half)]);
    expect(twist).toBeCloseTo(0, 6);
    expect(swing[0]).toBeCloseTo(1.2, 6);
  });

  it("the twist bone takes its share of the source's roll", () => {
    const half = Math.PI / 4; // source rolled 90 degrees
    const [, y, , w] = twistRotation({ bone: "t", source: "s", axis: "Y", share: 0.5 }, [0, Math.sin(half), 0, Math.cos(half)]);
    expect(2 * Math.atan2(y, w)).toBeCloseTo(Math.PI / 4, 6);
  });
});
