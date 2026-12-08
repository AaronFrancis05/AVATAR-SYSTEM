import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { parse } from "yaml";
import { ConversationMotion, DEFAULT_EXPRESSION } from "../src/conversation";
import { EXPRESSIONS, EXPRESSION_KEYS, ExpressionLayer, type ExpressionName } from "../src/expressions";

const SPEC = fileURLToPath(new URL("../../../specs/expressions.yaml", import.meta.url));
const DT = 1 / 60;

function run(layer: ExpressionLayer, seconds: number, speaking: boolean) {
  let w: Record<string, number> = {};
  for (let t = 0; t < seconds; t += DT) w = layer.step(DT, speaking);
  return w;
}

describe("expression recipes", () => {
  it("match specs/expressions.yaml exactly", () => {
    const spec = parse(readFileSync(SPEC, "utf-8")) as {
      expressions: Record<string, { face: Record<string, number>; mouth_when_silent: Record<string, number> }>;
    };
    const fromSpec = Object.fromEntries(Object.entries(spec.expressions).map(
      ([name, e]) => [name, { face: e.face ?? {}, mouthWhenSilent: e.mouth_when_silent ?? {} }]));
    expect(EXPRESSIONS).toEqual(fromSpec);
  });

  it("keep brows, eyes and cheeks off the always-on part's mouth keys", () => {
    for (const recipe of Object.values(EXPRESSIONS)) {
      for (const key of Object.keys(recipe.face)) expect(key).toMatch(/^(brow|eye)/);
      for (const key of Object.keys(recipe.mouthWhenSilent)) expect(key).toMatch(/^(mouth|cheek)/);
    }
  });
});

describe("ExpressionLayer", () => {
  it("reaches the recipe times the strength, silent mouth included, when not speaking", () => {
    const layer = new ExpressionLayer();
    layer.set("warm", 0.5);
    const w = run(layer, 3, false);
    expect(w.eyeSquintLeft).toBeCloseTo(0.25, 2);
    expect(w.mouthSmileLeft).toBeCloseTo(0.3, 2);
    expect(w.cheekSquintRight).toBeCloseTo(0.3, 2);
  });

  it("drops the mouth part within 0.2 s of speech and keeps the face part", () => {
    const layer = new ExpressionLayer();
    layer.set("warm", 1);
    run(layer, 3, false);
    const w = run(layer, 0.2, true);
    expect(w.mouthSmileLeft).toBeLessThan(0.05);
    expect(w.cheekSquintLeft).toBeLessThan(0.05);
    expect(w.eyeSquintLeft).toBeCloseTo(0.5, 2);
    const back = run(layer, 2.5, false);
    expect(back.mouthSmileLeft).toBeGreaterThan(0.55);
  });

  it("fades to the rest face on neutral, and never goes past 1", () => {
    const layer = new ExpressionLayer();
    for (const name of Object.keys(EXPRESSIONS) as ExpressionName[]) {
      layer.set(name, 3); // clamped to 1
      for (const value of Object.values(run(layer, 2, false))) {
        expect(value).toBeGreaterThanOrEqual(0);
        expect(value).toBeLessThanOrEqual(1);
      }
    }
    layer.set("neutral");
    for (const key of EXPRESSION_KEYS) expect(run(layer, 3, false)[key]).toBeLessThan(0.01);
    expect(() => layer.set("angry" as ExpressionName)).toThrow();
  });
});

describe("the live default", () => {
  it("starts warm at 0.5 when asked, neutral otherwise", () => {
    expect(DEFAULT_EXPRESSION).toEqual({ name: "warm", strength: 0.5 });
    expect(new ConversationMotion(Math.random, { expression: DEFAULT_EXPRESSION }).expression.current).toEqual(DEFAULT_EXPRESSION);
    expect(new ConversationMotion().expression.current.name).toBe("neutral");
  });
});
