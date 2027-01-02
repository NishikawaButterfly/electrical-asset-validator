// The language logic of the page, without a document.
import { describe, expect, it } from "vitest";

interface Translator {
  code: string;
  dir: string;
  has(key: string): boolean;
  t(key: string, values?: Record<string, string | number>): string;
  plural(key: string, count: number, values?: Record<string, string | number>): string;
  number(value: number, options?: Intl.NumberFormatOptions): string;
  date(value: Date, options?: Intl.DateTimeFormatOptions): string;
}

interface Logic {
  LANGUAGES: readonly { code: string; name: string; dir: string }[];
  FALLBACK_LANGUAGE: string;
  STORAGE_KEY: string;
  PLURAL_CATEGORIES: readonly string[];
  matchLanguage(tag: unknown): string | null;
  chooseLanguage(options?: {
    search?: string;
    stored?: string | null;
    preferred?: readonly string[];
  }): string;
  readStoredLanguage(storageOf: () => unknown): string | null;
  storeLanguage(storageOf: () => unknown, code: string): boolean;
  directionOf(code: string): string;
  numberLocale(code: string): string;
  dateLocale(code: string): string;
  fill(
    template: string,
    values?: Record<string, string | number>,
    options?: { isolate?: boolean },
  ): string;
  placeholdersOf(template: string): string[];
  piecesOf(template: string): unknown[];
  isolated(value: string, always?: boolean): string;
  pluralCategoriesOf(code: string): string[];
  sentenceGap(code: string): string;
  createTranslator(
    code: string,
    messages?: Record<string, string>,
    fallback?: Record<string, string>,
  ): Translator;
}

// The module is loaded inside each test, so a test fails on its own when the module is missing.
const MODULE = "./i18n";
const load = (): Promise<Logic> => import(/* @vite-ignore */ MODULE);

const CODES = ["en", "es", "zh-Hans", "ar", "de", "hi", "th", "pl", "fr", "ru", "ja"];

function memoryStorage(initial: Record<string, string> = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, String(value)),
  };
}

describe("the language logic of the page", () => {
  it("lists the eleven languages of the selector in order, each under its own name", async () => {
    const { LANGUAGES, FALLBACK_LANGUAGE, STORAGE_KEY } = await load();
    expect(LANGUAGES.map((language) => [language.code, language.name, language.dir])).toEqual([
      ["en", "English", "ltr"],
      ["es", "Español", "ltr"],
      ["zh-Hans", "简体中文", "ltr"],
      ["ar", "العربية", "rtl"],
      ["de", "Deutsch", "ltr"],
      ["hi", "हिन्दी", "ltr"],
      ["th", "ไทย", "ltr"],
      ["pl", "Polski", "ltr"],
      ["fr", "Français", "ltr"],
      ["ru", "Русский", "ltr"],
      ["ja", "日本語", "ltr"],
    ]);
    expect(FALLBACK_LANGUAGE).toBe("en");
    expect(STORAGE_KEY).toBe("eav_language");
  });

  it("gives the language of the page that fits a tag of a browser", async () => {
    const { matchLanguage } = await load();
    const cases: Record<string, string> = {
      en: "en",
      "en-GB": "en",
      "es-MX": "es",
      ES: "es",
      "de-AT": "de",
      "ar-EG": "ar",
      "hi-IN": "hi",
      "th-TH": "th",
      "pl-PL": "pl",
      "fr-CA": "fr",
      "ru-RU": "ru",
      ja: "ja",
      "ja-JP": "ja",
      "zh-Hans": "zh-Hans",
      "zh-hans-cn": "zh-Hans",
      " de ": "de",
    };
    for (const [tag, expected] of Object.entries(cases)) {
      expect(matchLanguage(tag), tag).toBe(expected);
    }
  });

  it("gives the simplified script for any Chinese", async () => {
    const { matchLanguage } = await load();
    for (const tag of ["zh", "zh-CN", "zh-TW", "zh-Hant-HK", "zh_CN", "ZH-sg"]) {
      expect(matchLanguage(tag), tag).toBe("zh-Hans");
    }
  });

  it("gives no language for a tag that fits none of the page", async () => {
    const { matchLanguage } = await load();
    for (const tag of ["it", "pt-BR", "", "  ", "x", "english", null, undefined, 42, {}]) {
      expect(matchLanguage(tag), String(tag)).toBeNull();
    }
  });

  it("lets the address win over the stored choice, which wins over the browser", async () => {
    const { chooseLanguage } = await load();
    const browser = ["it-IT", "th-TH", "de"];
    expect(chooseLanguage({ search: "?lang=ar", stored: "es", preferred: browser })).toBe("ar");
    expect(chooseLanguage({ search: "?x=1&lang=zh-TW", stored: "es" })).toBe("zh-Hans");
    expect(chooseLanguage({ search: "", stored: "es", preferred: browser })).toBe("es");
    expect(chooseLanguage({ search: "?lang=it", stored: "es", preferred: browser })).toBe("es");
    expect(chooseLanguage({ search: "?lang=", stored: "xx", preferred: browser })).toBe("th");
    expect(chooseLanguage({ search: "", stored: null, preferred: ["pl"] })).toBe("pl");
    expect(chooseLanguage({ preferred: ["it-IT", "fr-CA", "en"] })).toBe("fr");
  });

  it("is English when nothing else fits", async () => {
    const { chooseLanguage } = await load();
    expect(chooseLanguage()).toBe("en");
    expect(chooseLanguage({ search: "?lang=it", stored: "pt", preferred: ["it", "sv"] })).toBe(
      "en",
    );
    expect(chooseLanguage({ search: "", stored: null, preferred: undefined })).toBe("en");
  });

  it("reads and writes a stored choice under the key of the product", async () => {
    const { readStoredLanguage, storeLanguage, STORAGE_KEY } = await load();
    const storage = memoryStorage();
    expect(readStoredLanguage(() => storage)).toBeNull();
    expect(storeLanguage(() => storage, "ar")).toBe(true);
    expect(storage.getItem(STORAGE_KEY)).toBe("ar");
    expect(readStoredLanguage(() => storage)).toBe("ar");
    expect(readStoredLanguage(() => memoryStorage({ [STORAGE_KEY]: "klingon" }))).toBeNull();
  });

  it("tolerates a storage that fails", async () => {
    const { readStoredLanguage, storeLanguage, chooseLanguage } = await load();
    const refused = () => {
      throw new Error("The storage is refused.");
    };
    const broken = () => ({ getItem: refused, setItem: refused });
    expect(readStoredLanguage(refused)).toBeNull();
    expect(readStoredLanguage(broken)).toBeNull();
    expect(storeLanguage(refused, "de")).toBe(false);
    expect(storeLanguage(broken, "de")).toBe(false);
    expect(chooseLanguage({ stored: readStoredLanguage(refused), preferred: ["de"] })).toBe("de");
  });

  it("gives a placeholder its value, and leaves one without a value", async () => {
    const { fill, placeholdersOf, piecesOf } = await load();
    expect(fill("Step {index} of {total}.", { index: 2, total: 5 })).toBe("Step 2 of 5.");
    expect(fill("{a} and {a}", { a: "x" })).toBe("x and x");
    expect(fill("{a} {b}", { a: "x" })).toBe("x {b}");
    expect(fill("{a}", { a: "{b}", b: "no" })).toBe("{b}");
    expect(fill("No placeholder")).toBe("No placeholder");
    expect(placeholdersOf("{b} then {a} then {b}")).toEqual(["a", "b"]);
    expect(placeholdersOf("none")).toEqual([]);
    expect(piecesOf("when {a} or {b}.")).toEqual([
      { text: "when " },
      { name: "a" },
      { text: " or " },
      { name: "b" },
      { text: "." },
    ]);
    expect(piecesOf("{a}")).toEqual([{ name: "a" }]);
  });

  it("falls back to English for a sentence, and then to its key", async () => {
    const { createTranslator } = await load();
    const english = { "a.title": "Title", "a.text": "Text {n}", "a.only": "Only English" };
    const spanish = { "a.title": "Título", "a.text": "" };
    const translator = createTranslator("es", spanish, english);
    expect(translator.code).toBe("es");
    expect(translator.t("a.title")).toBe("Título");
    expect(translator.t("a.only")).toBe("Only English");
    expect(translator.t("a.text", { n: 3 })).toBe("Text 3");
    expect(translator.t("a.missing")).toBe("a.missing");
    expect(translator.has("a.only")).toBe(true);
    expect(translator.has("a.missing")).toBe(false);
    expect(translator.has("constructor")).toBe(false);
  });

  it("is English for a language that the page does not have", async () => {
    const { createTranslator, directionOf, numberLocale } = await load();
    const translator = createTranslator("it", {}, { "a.title": "Title" });
    expect(translator.code).toBe("en");
    expect(translator.dir).toBe("ltr");
    expect(translator.t("a.title")).toBe("Title");
    expect(directionOf("it")).toBe("ltr");
    expect(numberLocale("it")).toBe("en-US-u-nu-latn");
  });

  it("writes only Arabic from right to left", async () => {
    const { createTranslator, directionOf } = await load();
    for (const code of CODES) {
      const expected = code === "ar" ? "rtl" : "ltr";
      expect(directionOf(code), code).toBe(expected);
      expect(createTranslator(code, {}, {}).dir, code).toBe(expected);
    }
  });

  it("takes the plural form of the language for a count", async () => {
    const { createTranslator } = await load();
    const english = { "n.records#one": "{count} record", "n.records#other": "{count} records" };
    const en = createTranslator("en", english, english);
    expect(en.plural("n.records", 1)).toBe("1 record");
    expect(en.plural("n.records", 0)).toBe("0 records");
    expect(en.plural("n.records", 2)).toBe("2 records");
    // The count is grouped as the other numbers of the language are.
    expect(en.plural("n.records", 1200)).toBe("1,200 records");
    const german = createTranslator("de", { "n.records#other": "{count} Eintr\u00e4ge" }, english);
    expect(german.plural("n.records", 1200)).toBe("1.200 Eintr\u00e4ge");
    const hindi = createTranslator("hi", { "n.records#other": "{count}" }, english);
    expect(hindi.plural("n.records", 1250000)).toBe("12,50,000");

    const arabic = Object.fromEntries(
      ["zero", "one", "two", "few", "many", "other"].map((form) => [`n.records#${form}`, form]),
    );
    const ar = createTranslator("ar", arabic, english);
    const forms = { 0: "zero", 1: "one", 2: "two", 3: "few", 10: "few", 11: "many", 99: "many", 100: "other" };
    for (const [count, form] of Object.entries(forms)) {
      expect(ar.plural("n.records", Number(count)), count).toBe(form);
    }

    const chinese = createTranslator("zh-Hans", { "n.records#other": "{count} 条记录" }, english);
    expect(chinese.plural("n.records", 1)).toBe("1 条记录");
  });

  it("takes one of the four plural forms of Polish for a count", async () => {
    const { createTranslator, pluralCategoriesOf } = await load();
    expect(pluralCategoriesOf("pl").slice().sort()).toEqual(["few", "many", "one", "other"]);
    const polish = Object.fromEntries(
      ["one", "few", "many", "other"].map((form) => [`n.records#${form}`, form]),
    );
    const pl = createTranslator("pl", polish, {});
    const forms = { 1: "one", 2: "few", 4: "few", 5: "many", 12: "many", 22: "few", 25: "many", 1.5: "other" };
    for (const [count, form] of Object.entries(forms)) {
      expect(pl.plural("n.records", Number(count)), count).toBe(form);
    }
  });

  it("takes the plural form of French, of Russian and of Japanese for a count", async () => {
    const { createTranslator, pluralCategoriesOf } = await load();
    const expected: Record<string, [string[], [number, string][]]> = {
      // Zero is singular in French, and a whole number of millions has a form of its own.
      fr: [
        ["many", "one", "other"],
        [[0, "one"], [1, "one"], [1.5, "one"], [2, "other"], [1000000, "many"]],
      ],
      ru: [
        ["few", "many", "one", "other"],
        [
          [0, "many"],
          [1, "one"],
          [2, "few"],
          [5, "many"],
          [11, "many"],
          [21, "one"],
          [22, "few"],
          [1.5, "other"],
        ],
      ],
      ja: [["other"], [[0, "other"], [1, "other"], [2, "other"], [1000000, "other"]]],
    };
    for (const [code, [forms, counts]] of Object.entries(expected)) {
      expect(pluralCategoriesOf(code).slice().sort(), code).toEqual(forms);
      const messages = Object.fromEntries(forms.map((form) => [`n.records#${form}`, form]));
      const translator = createTranslator(code, messages, {});
      for (const [count, form] of counts) {
        expect(translator.plural("n.records", count), `${code} ${count}`).toBe(form);
      }
    }
  });

  it("falls back to other for a missing plural form, and then to English", async () => {
    const { createTranslator } = await load();
    const english = { "n.records#one": "{count} record", "n.records#other": "{count} records" };
    const partial = createTranslator("ar", { "n.records#other": "أخرى {count}" }, english);
    expect(partial.plural("n.records", 2)).toBe("أخرى \u20682\u2069");
    const empty = createTranslator("ar", {}, english);
    expect(empty.plural("n.records", 1)).toBe("\u20681\u2069 record");
    expect(empty.plural("n.records", 2)).toBe("\u20682\u2069 records");
    expect(empty.plural("n.missing", 2)).toBe("n.missing");
  });

  it("keeps the direction of a value in a sentence that reads from right to left", async () => {
    const { createTranslator, fill, isolated } = await load();
    const english = { done: "{file} has {count} findings.", "n#other": "{count} of {name}" };
    // English is written as before, byte for byte.
    const en = createTranslator("en", english, english);
    expect(en.t("done", { file: "Rev B.csv", count: 600 })).toBe("Rev B.csv has 600 findings.");
    expect(fill("{a} and {b}", { a: "x", b: 2 })).toBe("x and 2");
    // A value with a letter of a right-to-left script is isolated in every language.
    expect(en.t("done", { file: "\u0645\u0633\u0627\u0631 B", count: 600 })).toBe(
      "\u2068\u0645\u0633\u0627\u0631 B\u2069 has 600 findings.",
    );
    expect(isolated("\u05d0")).toBe("\u2068\u05d0\u2069");
    expect(isolated("B")).toBe("B");
    expect(isolated("", true)).toBe("");
    // In Arabic every value is isolated, a number and a Latin name too.
    const ar = createTranslator("ar", { done: "\u00ab{file}\u00bb {count}", "n#other": "{count} {name}" }, english);
    expect(ar.t("done", { file: "Rev B.csv", count: 600 })).toBe(
      "\u00ab\u2068Rev B.csv\u2069\u00bb \u2068600\u2069",
    );
    expect(ar.plural("n", 1200, { name: "B" })).toBe("\u20681,200\u2069 \u2068B\u2069");
    // A placeholder without a value stays as it is written, without marks.
    expect(ar.t("done", { count: 1 })).toBe("\u00ab{file}\u00bb \u20681\u2069");
  });

  it("isolates a value with a right-to-left letter outside the basic plane", async () => {
    const { createTranslator } = await load();
    const translator = createTranslator("en", { "a.name": "Name {name}." }, {});
    expect(translator.t("a.name", { name: "B" })).toBe("Name B.");
    expect(translator.t("a.name", { name: "\u{10900}" })).toBe("Name \u2068\u{10900}\u2069.");
    expect(translator.t("a.name", { name: "\u{1E900}" })).toBe("Name \u2068\u{1E900}\u2069.");
  });

  it("knows plural forms that the browser has for each language", async () => {
    const { pluralCategoriesOf, PLURAL_CATEGORIES } = await load();
    for (const code of CODES) {
      const categories = pluralCategoriesOf(code);
      expect(categories, code).toContain("other");
      for (const category of categories) {
        expect(PLURAL_CATEGORIES, `${code} ${category}`).toContain(category);
      }
    }
    expect(pluralCategoriesOf("ar")).toHaveLength(6);
  });

  it("writes numbers with Latin digits in every language", async () => {
    const { createTranslator, numberLocale } = await load();
    for (const code of CODES) {
      expect(numberLocale(code), code).toMatch(/-u-nu-latn$/);
      const written = createTranslator(code, {}, {}).number(1234567.891, {
        maximumFractionDigits: 2,
      });
      expect(written, code).toMatch(/^[0-9][0-9.,\u00a0\u202f' ]*[0-9]$/);
      expect(written.replace(/[^0-9]/g, ""), code).toBe("123456789");
    }
    // Without the extension these regions write other digits, so the extension is what holds.
    for (const region of ["ar-EG", "hi-IN-u-nu-deva", "th-TH-u-nu-thai"]) {
      expect(new Intl.NumberFormat(region).format(123), region).not.toMatch(/[0-9]/);
    }
  });

  it("writes a percentage as the language writes it, with Latin digits", async () => {
    const { createTranslator } = await load();
    const options = { style: "percent", maximumFractionDigits: 2 } as const;
    const written = (code: string, value: number) =>
      createTranslator(code, {}, {}).number(value, options);
    expect(written("en", 0.9467)).toBe("94.67%");
    expect(written("en", 1)).toBe("100%");
    expect(written("de", 0.9467)).toBe("94,67\u00a0%");
    expect(written("es", 0.9467)).toBe("94,67\u00a0%");
    expect(written("es", 1)).toBe("100\u00a0%");
    expect(written("pl", 0.9467)).toBe("94,67%");
    expect(written("ja", 0.9467)).toBe("94.67%");
    expect(written("ar", 0.9467)).toMatch(/^94\.67[\u200e\u200f\u061c]?%[\u200e\u200f\u061c]?$/);
  });

  it("follows the language for the separators of a number", async () => {
    const { createTranslator } = await load();
    const options = { maximumFractionDigits: 2, minimumFractionDigits: 0 };
    const written = (code: string) => createTranslator(code, {}, {}).number(1234567.891, options);
    expect(written("en")).toBe("1,234,567.89");
    expect(written("de")).toBe("1.234.567,89");
    expect(written("es")).toBe("1.234.567,89");
    expect(written("hi")).toBe("12,34,567.89");
    expect(written("ar")).toBe("1,234,567.89");
    expect(written("th")).toBe("1,234,567.89");
    expect(written("zh-Hans")).toBe("1,234,567.89");
    expect(written("ja")).toBe("1,234,567.89");
  });

  it("groups a Polish number as the standard data of the language does", async () => {
    const { createTranslator } = await load();
    const pl = createTranslator("pl", {}, {});
    // The separator comes from the data of the language and is not typed here.
    const parts = new Intl.NumberFormat("pl-u-nu-latn").formatToParts(1234567.89);
    const group = parts.find((part) => part.type === "group")?.value ?? "";
    expect(group).toMatch(/^[\u00a0\u202f]$/);
    expect(pl.number(1234567.89)).toBe(`1${group}234${group}567,89`);
    // A number of four digits is not grouped.
    expect(pl.number(1234.5)).toBe("1234,5");
  });

  it("writes the numbers of French and of Russian with the spaces of the standard data", async () => {
    const { createTranslator } = await load();
    for (const code of ["fr", "ru"]) {
      const translator = createTranslator(code, {}, {});
      const partOf = (parts: Intl.NumberFormatPart[], type: string) =>
        parts.find((part) => part.type === type)?.value ?? "";
      // Each space comes from the data of the language and is not typed here.
      const group = partOf(
        new Intl.NumberFormat(`${code}-u-nu-latn`).formatToParts(1234567.89),
        "group",
      );
      const space = partOf(
        new Intl.NumberFormat(`${code}-u-nu-latn`, { style: "percent" }).formatToParts(0.5),
        "literal",
      );
      expect(group, code).toMatch(/^[\u00a0\u202f]$/);
      expect(space, code).toMatch(/^[\u00a0\u202f]$/);
      expect(translator.number(1234567.89), code).toBe(`1${group}234${group}567,89`);
      expect(translator.number(1234.5), code).toBe(`1${group}234,5`);
      expect(
        translator.number(0.9467, { style: "percent", maximumFractionDigits: 2 }),
        code,
      ).toBe(`94,67${space}%`);
    }
  });

  it("puts a space between two sentences, but not in Chinese and in Japanese", async () => {
    const { sentenceGap } = await load();
    for (const code of CODES) {
      // Their full stop is as wide as a letter and holds its own space.
      expect(sentenceGap(code), code).toBe(["zh-Hans", "ja"].includes(code) ? "" : " ");
    }
  });

  it("writes a date with Latin digits and the Gregorian calendar in every language", async () => {
    const { createTranslator, dateLocale } = await load();
    const day = new Date(Date.UTC(2026, 6, 30, 21, 30));
    const options = { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" } as const;
    for (const code of CODES) {
      expect(dateLocale(code), code).toMatch(/-u-ca-gregory-nu-latn$/);
      const written = createTranslator(code, {}, {}).date(day, options);
      expect(written, code).toMatch(/2026/);
      expect(written, code).toMatch(/30/);
      expect(written, code).not.toMatch(/[\u0660-\u0669\u0966-\u096f\u0e50-\u0e59]/);
    }
    // The space before PM is a narrow one in newer data of the language.
    expect(createTranslator("en", {}, {}).date(day, options)).toMatch(
      /^Jul 30, 2026, 9:30[ \u202f]PM$/,
    );
    // Without the calendar Thai counts the years of the Buddhist era.
    expect(new Intl.DateTimeFormat("th-TH", options).format(day)).toMatch(/2569/);
  });
});
