import { describe, expect, it } from "vitest";
import fixtures from "../fixtures/visemes.json";
import { chunkSeconds, parseVisemeChunk } from "../src/index";

describe("parseVisemeChunk", () => {
  it.each(fixtures.valid.map((m) => [`seq ${m.seq}`, m]))("accepts %s", (_name, message) => {
    expect(parseVisemeChunk(message).utt).toBe("r1");
  });

  it.each(fixtures.invalid.map((c) => [c.why, c.message]))("rejects %s", (_why, message) => {
    expect(() => parseVisemeChunk(message)).toThrow(/bad viseme chunk/);
  });

  it("survives a JSON round trip, as on the data channel", () => {
    const chunk = parseVisemeChunk(JSON.parse(JSON.stringify(fixtures.valid[0])));
    expect(chunkSeconds(chunk)).toBeCloseTo(5 / 30);
  });
});
