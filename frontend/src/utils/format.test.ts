import { describe, expect, it } from "vitest";
import { describeRun, visible } from "./format";

describe("visible", () => {
  it.each([
    ["Main  panel", "Main  panel"],
    ["Main\u00a0panel", "Main\\xa0panel"],
    ["Main\u200bpanel", "Main\\u200bpanel"],
    ["a\tb\nc\u0007", "a\\tb\\nc\\x07"],
    ["\u{e0001}", "\\U000e0001"],
    ["Κύριος 配电室 <b>", "Κύριος 配电室 <b>"],
  ])("writes what cannot be seen in %j as its escape", (text, shown) => {
    expect(visible(text)).toBe(shown);
  });
});

describe("describeRun", () => {
  it("gives the time in UTC and the version, or says that it has none", () => {
    const created_at = "2026-07-30T23:30:59.5+02:00";
    expect(describeRun({ created_at, software_version: "0.4.0" })).toBe(
      "Run at 2026-07-30 21:30 UTC, software version 0.4.0",
    );
    expect(describeRun({ created_at, software_version: null })).toBe(
      "Run at 2026-07-30 21:30 UTC, software version not recorded",
    );
  });
});
