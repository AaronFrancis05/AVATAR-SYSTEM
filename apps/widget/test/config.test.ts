import { describe, expect, it } from "vitest";
import { readConfig } from "../src/config";

const SRC = "https://avatars.remwa.tech/widget/v1.js";
const PAGE = "https://shop.example/help/";

describe("widget script-tag settings (FR-DEV-01)", () => {
  it("needs only data-session-url, resolved against the page; avatar files come from the widget's site", () => {
    expect(readConfig({ sessionUrl: "/api/avatar-session" }, SRC, PAGE)).toEqual({
      sessionUrl: "https://shop.example/api/avatar-session", name: "the assistant", avatar: "AV-01", mode: "floating",
      target: null, language: "en", assets: "https://avatars.remwa.tech/avatars/", api: "https://avatars.remwa.tech",
    });
  });

  it("takes inline mode with a target, a name, a language and another asset base", () => {
    expect(readConfig({ sessionUrl: "s", mode: "inline", target: "#x", name: "  Amara ", language: "lg",
      assets: "https://cdn.example/a" }, SRC, PAGE)).toMatchObject({
      mode: "inline", target: "#x", name: "Amara", language: "lg", assets: "https://cdn.example/a/",
      sessionUrl: "https://shop.example/help/s",
    });
  });

  it("explains each wrong setting", () => {
    expect(() => readConfig({}, SRC, PAGE)).toThrow(/data-session-url is missing/);
    expect(() => readConfig({ sessionUrl: "s", avatar: "../x" }, SRC, PAGE)).toThrow(/not an avatar ID/);
    expect(() => readConfig({ sessionUrl: "s", mode: "popup" }, SRC, PAGE)).toThrow(/floating or inline/);
    expect(() => readConfig({ sessionUrl: "s", mode: "inline" }, SRC, PAGE)).toThrow(/needs data-target/);
    expect(() => readConfig({ sessionUrl: "s", language: "<b>" }, SRC, PAGE)).toThrow(/not a language code/);
  });

  it("keeps a long name short", () => {
    expect(readConfig({ sessionUrl: "s", name: "x".repeat(80) }, SRC, PAGE).name).toHaveLength(40);
  });
});
