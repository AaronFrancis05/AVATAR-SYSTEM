/**
 * Facial expression presets MO-FACE-* (prompt M4) for the live player. The recipes are
 * specs/expressions.yaml, copied here because the browser cannot read the specs folder;
 * test/expressions.test.ts fails if the two ever differ.
 *
 * `face` (brows, eyes) is on at the chosen strength all the time; it moves the lips at most
 * 0.25 mm (measured by make_expressions.py on AV-01 and AV-02), so the visemes keep their shape.
 * `mouthWhenSilent` (smile, cheek raise, press) is on only while the avatar is not speaking:
 * visemes always win on the mouth (development plan, layers at runtime).
 */

export type ExpressionName = "neutral" | "warm" | "encouraging" | "concerned" | "surprised";

export interface ExpressionRecipe {
  face: Record<string, number>;
  mouthWhenSilent: Record<string, number>;
}

export const EXPRESSIONS: Record<ExpressionName, ExpressionRecipe> = {
  neutral: { face: {}, mouthWhenSilent: {} },
  warm: {
    face: { eyeSquintLeft: 0.5, eyeSquintRight: 0.5, browInnerUp: 0.15, browOuterUpLeft: 0.2, browOuterUpRight: 0.2 },
    mouthWhenSilent: { mouthSmileLeft: 0.6, mouthSmileRight: 0.6, cheekSquintLeft: 0.6, cheekSquintRight: 0.6 },
  },
  encouraging: {
    face: { browInnerUp: 0.5, browOuterUpLeft: 0.6, browOuterUpRight: 0.6, eyeWideLeft: 0.25, eyeWideRight: 0.25 },
    mouthWhenSilent: { mouthSmileLeft: 0.45, mouthSmileRight: 0.45, cheekSquintLeft: 0.35, cheekSquintRight: 0.35 },
  },
  concerned: {
    face: { browInnerUp: 0.9, browDownLeft: 0.45, browDownRight: 0.45, eyeSquintLeft: 0.25, eyeSquintRight: 0.25 },
    mouthWhenSilent: { mouthPressLeft: 0.25, mouthPressRight: 0.25 },
  },
  surprised: {
    face: { browInnerUp: 0.9, browOuterUpLeft: 1.0, browOuterUpRight: 1.0, eyeWideLeft: 0.9, eyeWideRight: 0.9 },
    mouthWhenSilent: {},
  },
};

/** Every shape key any expression uses. */
export const EXPRESSION_KEYS: string[] = [...new Set(Object.values(EXPRESSIONS).flatMap(
  (r) => [...Object.keys(r.face), ...Object.keys(r.mouthWhenSilent)]))].sort();

const MOUTH_KEYS = new Set(Object.values(EXPRESSIONS).flatMap((r) => Object.keys(r.mouthWhenSilent)));

/** Seconds to ease: to a new expression, the silent mouth off when speech starts, and back on. */
export const EASE = { change: 0.3, mouthOff: 0.06, mouthOn: 0.5 };

/**
 * The current expression's weights, eased. Set an expression and a strength (0 to 1) at any
 * time; step every frame with whether the avatar is speaking.
 */
export class ExpressionLayer {
  private name: ExpressionName = "neutral";
  private strength = 0;
  private readonly weights: Record<string, number> = Object.fromEntries(EXPRESSION_KEYS.map((k) => [k, 0]));

  set(name: ExpressionName, strength = 1): void {
    if (!(name in EXPRESSIONS)) throw new Error(`no expression ${name}`);
    this.name = name;
    this.strength = Math.min(Math.max(strength, 0), 1);
  }

  get current(): { name: ExpressionName; strength: number } {
    return { name: this.name, strength: this.strength };
  }

  step(dt: number, speaking: boolean): Record<string, number> {
    const { face, mouthWhenSilent } = EXPRESSIONS[this.name];
    for (const key of EXPRESSION_KEYS) {
      const mouth = MOUTH_KEYS.has(key);
      const target = ((face[key] ?? 0) + (speaking ? 0 : mouthWhenSilent[key] ?? 0)) * this.strength;
      const seconds = mouth ? (target < this.weights[key] && speaking ? EASE.mouthOff : speaking ? EASE.change : EASE.mouthOn)
        : EASE.change;
      this.weights[key] += (target - this.weights[key]) * Math.min(1, dt / seconds);
    }
    return { ...this.weights };
  }
}
