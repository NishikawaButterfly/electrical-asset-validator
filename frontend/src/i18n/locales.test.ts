/// <reference types="node" />
// The language files of the page, compared with the English one.
//
// src/locales/en.json is the source. Each other language has a file with the same entries.
// An entry for a count is written once for each plural form of the language, as "key#form",
// and has exactly the forms that Intl.PluralRules names for that language.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { SAME_AS_ENGLISH } from "./same-as-english";

const CODES = ["en", "es", "zh-Hans", "ar", "de", "hi", "th", "pl", "fr", "ru", "ja"];
const FORMS = ["zero", "one", "two", "few", "many", "other"];
const KEY = /^[a-z][A-Za-z0-9_]*(\.[A-Za-z0-9_-]+)+(#[a-z]+)?$/;
const PLACEHOLDER = /\{([A-Za-z][A-Za-z0-9]*)\}/g;
// The forms in which a language can write the number as a word, and so leave {count} out.
const COUNT_AS_WORD = ["zero", "one", "two"];

type Messages = Record<string, string>;

// Each file is read inside a test, so a test fails on its own when a file is missing.
function read(code: string): Messages {
  const file = join(import.meta.dirname, "..", "locales", `${code}.json`);
  return JSON.parse(readFileSync(file, "utf8")) as Messages;
}

function placeholders(value: string): string[] {
  return [...new Set([...value.matchAll(PLACEHOLDER)].map((match) => match[1]))].sort();
}

const baseOf = (key: string) => key.split("#")[0];
const formOf = (key: string) => (key.includes("#") ? key.split("#")[1] : null);

function plainKeys(messages: Messages): string[] {
  return Object.keys(messages)
    .filter((key) => formOf(key) === null)
    .sort();
}

function pluralBases(messages: Messages): string[] {
  return [
    ...new Set(
      Object.keys(messages)
        .filter((key) => formOf(key) !== null)
        .map(baseOf),
    ),
  ].sort();
}

function formsOf(messages: Messages, base: string): string[] {
  return Object.keys(messages)
    .filter((key) => formOf(key) !== null && baseOf(key) === base)
    .map((key) => formOf(key) as string)
    .sort();
}

describe("the folder of the language files", () => {
  it("has a file for each language of the selector, and no other", () => {
    const logic = readFileSync(join(import.meta.dirname, "i18n.ts"), "utf8");
    const listed = [...logic.matchAll(/\bcode: "([^"]+)"/g)].map((match) => match[1]);
    // A language that is added to the page is checked below as the others are.
    expect(listed).toEqual(CODES);
    const files = readdirSync(join(import.meta.dirname, "..", "locales"));
    expect(files.sort()).toEqual(CODES.map((code) => `${code}.json`).sort());
  });
});

describe.each(CODES)("the language file of %s", (code) => {
  it("is a flat list of sentences, none of them empty", () => {
    const messages = read(code);
    expect(Object.prototype.toString.call(messages)).toBe("[object Object]");
    for (const [key, value] of Object.entries(messages)) {
      expect(key).toMatch(KEY);
      expect(typeof value, key).toBe("string");
      expect(value.trim(), `${key} is empty`).not.toBe("");
      expect(value, `${key} has a space at an end`).toBe(value.trim());
    }
  });

  it("holds text, without markup and without a broken placeholder", () => {
    for (const [key, value] of Object.entries(read(code))) {
      expect(value, key).not.toMatch(/<\/?[A-Za-z]|&[a-z]+;|&#/);
      expect(value.replace(PLACEHOLDER, "").search(/[{}]/), `${key} has a stray brace`).toBe(-1);
    }
  });

  it("has the entries of the English file", () => {
    const english = read("en");
    const messages = read(code);
    expect(plainKeys(messages)).toEqual(plainKeys(english));
    expect(pluralBases(messages)).toEqual(pluralBases(english));
  });

  it("has the plural forms of the language for an entry for a count", () => {
    const messages = read(code);
    const expected = new Intl.PluralRules(code).resolvedOptions().pluralCategories.slice().sort();
    for (const form of expected) {
      expect(FORMS).toContain(form);
    }
    for (const base of pluralBases(messages)) {
      expect(formsOf(messages, base), base).toEqual(expected);
    }
  });

  it("has the placeholders of the English file", () => {
    const english = read("en");
    const messages = read(code);
    for (const key of plainKeys(english)) {
      expect(placeholders(messages[key] ?? ""), key).toEqual(placeholders(english[key]));
    }
    for (const base of pluralBases(english)) {
      const expected = placeholders(english[`${base}#other`]);
      for (const form of formsOf(messages, base)) {
        const given = placeholders(messages[`${base}#${form}`]);
        const wanted = COUNT_AS_WORD.includes(form)
          ? expected.filter((name) => name !== "count" || given.includes("count"))
          : expected;
        expect(given, `${base}#${form}`).toEqual(wanted);
      }
    }
  });

  it.skipIf(code === "en")("leaves no sentence in English, except the listed ones", () => {
    const english = read("en");
    const messages = read(code);
    const listed = new Set([...SAME_AS_ENGLISH.all, ...SAME_AS_ENGLISH[code]]);
    const left = Object.keys(messages).filter((key) => {
      const source = english[key] ?? english[`${baseOf(key)}#other`];
      return messages[key] === source && !listed.has(key) && !listed.has(baseOf(key));
    });
    expect(left).toEqual([]);
  });
});

describe("the list of entries that may read as in English", () => {
  it("has the ten other languages", () => {
    expect(Object.keys(SAME_AS_ENGLISH).sort()).toEqual(
      ["all", ...CODES.filter((code) => code !== "en")].sort(),
    );
  });

  it("names entries of the English file", () => {
    const english = read("en");
    for (const key of Object.values(SAME_AS_ENGLISH).flat()) {
      expect(
        Object.keys(english).some((name) => name === key || baseOf(name) === key),
        key,
      ).toBe(true);
    }
  });
});

describe("the English file", () => {
  it("names the product as the page without scripts does", () => {
    const page = readFileSync(join(import.meta.dirname, "..", "..", "index.html"), "utf8");
    const title = /<title>([^<]*)<\/title>/.exec(page)?.[1];
    expect(read("en")["document.title"]).toBe(title);
  });

  it("has the sentence for a language that could not be loaded", () => {
    expect(read("en")["language.unavailable"]).toBe("This language could not be loaded.");
  });
});
