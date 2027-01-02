/// <reference types="node" />
// The fonts of Chinese and Japanese, which share characters and draw them in different shapes.
//
// A general name, such as system-ui, stands for the font of the system. On a system in Chinese
// that font draws Japanese text with Chinese shapes, and the reverse on a system in Japanese.
// So the fonts of the language stand before any general name.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const JAPANESE = [
  "Hiragino Sans",
  "Yu Gothic UI",
  "Meiryo",
  "Noto Sans CJK JP",
  "Noto Sans JP",
];
const CHINESE = ["PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC"];
const GENERAL = [
  "system-ui",
  "ui-sans-serif",
  "-apple-system",
  "BlinkMacSystemFont",
  "sans-serif",
];

/** The names of the font list that the styles give to a language, in their order. */
function fontsOf(code: string): string[] {
  const styles = readFileSync(join(import.meta.dirname, "styles.css"), "utf8");
  const rule = new RegExp(`:root:lang\\(${code}\\) \\{[^}]*?font-family:([^;]+);`).exec(styles);
  return (rule?.[1] ?? "").split(",").map((name) => name.trim().replace(/"/g, ""));
}

describe.each([
  ["ja", JAPANESE, CHINESE],
  ["zh-Hans", CHINESE, JAPANESE],
])("the fonts of %s", (code, own, other) => {
  it("stand before the general names, and the fonts of the other language are not there", () => {
    const fonts = fontsOf(code);
    expect(fonts.filter((name) => own.includes(name))).toEqual(own);
    const general = fonts.findIndex((name) => GENERAL.includes(name));
    expect(general).toBeGreaterThan(-1);
    for (const name of own) {
      expect(fonts.indexOf(name), name).toBeLessThan(general);
    }
    expect(fonts.filter((name) => other.includes(name))).toEqual([]);
  });
});
