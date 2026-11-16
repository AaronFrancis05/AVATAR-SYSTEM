// Rig rules the browser has to run itself (B4): three.js runs no Blender drivers and a .glb
// holds no constraints. The rules come from <ID>.rig.json, written by export_web.py from
// specs/correctives.yaml. Pure maths, no three.js, so the tests can check it against Blender.

/** Quaternion as x, y, z, w. */
export type Quat = readonly [number, number, number, number];

export interface CorrectiveRule {
  key: string;
  bone: string;
  reading: "swing_x" | "swing_z" | "swing_angle";
  sign: number;
  start: number;
  full: number;
}

export interface TwistRule {
  bone: string;
  source: string;
  axis: "Y";
  share: number;
}

export interface RigRules {
  id: string;
  humanoid: Record<string, string>;
  meshes: string[];
  correctives: CorrectiveRule[];
  twist_bones: TwistRule[];
}

export function multiply(a: Quat, b: Quat): Quat {
  const [ax, ay, az, aw] = a;
  const [bx, by, bz, bw] = b;
  return [
    aw * bx + ax * bw + ay * bz - az * by,
    aw * by - ax * bz + ay * bw + az * bx,
    aw * bz + ax * by - ay * bx + az * bw,
    aw * bw - ax * bx - ay * by - az * bz,
  ];
}

export function conjugate(q: Quat): Quat {
  return [-q[0], -q[1], -q[2], q[3]];
}

/** A bone's rotation from rest, in the bone's own space: rest⁻¹ · current. */
export function fromRest(rest: Quat, current: Quat): Quat {
  return multiply(conjugate(rest), current);
}

/**
 * Split a rotation into swing then twist about the bone's Y axis (q = swing · twist), as
 * Blender's SWING_TWIST_Y does. Returns the twist angle, the swing's whole angle, and the swing
 * read per axis the way Blender's driver reads it: 2·asin of the swing quaternion's X and Z
 * parts. On a one-axis swing that is the angle; on a two-axis swing it is a little under the
 * rotation vector's component (checked against Blender in test/rig.test.ts).
 */
export function swingTwistY(q: Quat): { twist: number; swing: [number, number, number]; swingAngle: number } {
  let [x, y, z, w] = q;
  if (w < 0) [x, y, z, w] = [-x, -y, -z, -w]; // the shorter way round
  const length = Math.hypot(y, w);
  const perAxis = (part: number) => 2 * Math.asin(Math.min(Math.max(part, -1), 1));
  if (length < 1e-9) return { twist: 0, swing: [perAxis(x), 0, perAxis(z)], swingAngle: Math.PI };
  const twistQ: Quat = [0, y / length, 0, w / length];
  const twist = 2 * Math.atan2(twistQ[1], twistQ[3]);
  const [sx, , sz, sw] = multiply([x, y, z, w], conjugate(twistQ));
  const swingAngle = 2 * Math.atan2(Math.hypot(sx, sz), sw);
  return { twist, swing: [perAxis(sx), 0, perAxis(sz)], swingAngle };
}

/** Weight of one corrective key for its bone's rotation from rest. */
export function correctiveWeight(rule: CorrectiveRule, rotation: Quat): number {
  const { swing, swingAngle } = swingTwistY(rotation);
  const reading = rule.reading === "swing_x" ? swing[0] : rule.reading === "swing_z" ? swing[2] : swingAngle;
  return Math.min(Math.max((rule.sign * reading - rule.start) / (rule.full - rule.start), 0), 1);
}

/** A twist bone's rotation from rest: `share` of its source's twist, about its own Y axis. */
export function twistRotation(rule: TwistRule, sourceRotation: Quat): Quat {
  const half = (swingTwistY(sourceRotation).twist * rule.share) / 2;
  return [0, Math.sin(half), 0, Math.cos(half)];
}
