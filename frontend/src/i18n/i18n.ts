// The language logic of the page, without the document and without React: the page and the
// unit tests load it.

export const FALLBACK_LANGUAGE = "en";
// In the style of the key the page already has for the token, eav_api_token.
export const STORAGE_KEY = "eav_language";

export interface Language {
  readonly code: string;
  readonly name: string;
  readonly dir: "ltr" | "rtl";
}

// The order of the selector. Each name is written in its own language.
export const LANGUAGES: readonly Language[] = Object.freeze([
  Object.freeze({ code: "en", name: "English", dir: "ltr" } as const),
  Object.freeze({ code: "es", name: "Español", dir: "ltr" } as const),
  Object.freeze({ code: "zh-Hans", name: "简体中文", dir: "ltr" } as const),
  Object.freeze({ code: "ar", name: "العربية", dir: "rtl" } as const),
  Object.freeze({ code: "de", name: "Deutsch", dir: "ltr" } as const),
  Object.freeze({ code: "hi", name: "हिन्दी", dir: "ltr" } as const),
  Object.freeze({ code: "th", name: "ไทย", dir: "ltr" } as const),
  Object.freeze({ code: "pl", name: "Polski", dir: "ltr" } as const),
  Object.freeze({ code: "fr", name: "Français", dir: "ltr" } as const),
  Object.freeze({ code: "ru", name: "Русский", dir: "ltr" } as const),
  Object.freeze({ code: "ja", name: "日本語", dir: "ltr" } as const),
]);

export const PLURAL_CATEGORIES: readonly string[] = Object.freeze([
  "zero",
  "one",
  "two",
  "few",
  "many",
  "other",
]);

export type Messages = Readonly<Record<string, string>>;
export type Values = Readonly<Record<string, string | number>>;

const PLACEHOLDER = /\{([A-Za-z][A-Za-z0-9]*)\}/g;

export function isLanguage(code: unknown): boolean {
  return LANGUAGES.some((language) => language.code === code);
}

export function directionOf(code: string): "ltr" | "rtl" {
  return LANGUAGES.find((language) => language.code === code)?.dir ?? "ltr";
}

// The language of the page for a tag such as "es-MX", or null. Any Chinese gives zh-Hans.
export function matchLanguage(tag: unknown): string | null {
  if (typeof tag !== "string") {
    return null;
  }
  const wanted = tag.trim().replace(/_/g, "-").toLowerCase();
  if (!wanted) {
    return null;
  }
  const exact = LANGUAGES.find((language) => language.code.toLowerCase() === wanted);
  if (exact) {
    return exact.code;
  }
  const primary = wanted.split("-")[0];
  if (primary === "zh") {
    return "zh-Hans";
  }
  return LANGUAGES.find((language) => language.code.toLowerCase() === primary)?.code ?? null;
}

// The address first, then the stored choice, then the languages of the browser, then English.
export function chooseLanguage({
  search = "",
  stored = null,
  preferred = [],
}: {
  search?: string;
  stored?: string | null;
  preferred?: readonly string[];
} = {}): string {
  let fromAddress: string | null;
  try {
    fromAddress = new URLSearchParams(search).get("lang");
  } catch {
    fromAddress = null;
  }
  const candidates = [fromAddress, stored, ...(Array.isArray(preferred) ? preferred : [])];
  for (const candidate of candidates) {
    const match = matchLanguage(candidate);
    if (match) {
      return match;
    }
  }
  return FALLBACK_LANGUAGE;
}

type StorageOf = () => Pick<Storage, "getItem" | "setItem">;

// A browser can refuse the storage itself, so both functions take a function that returns it.
export function readStoredLanguage(storageOf: StorageOf): string | null {
  try {
    return matchLanguage(storageOf().getItem(STORAGE_KEY));
  } catch {
    return null;
  }
}

export function storeLanguage(storageOf: StorageOf, code: string): boolean {
  try {
    storageOf().setItem(STORAGE_KEY, code);
    return true;
  } catch {
    return false;
  }
}

// Latin digits in every language, and the separators of the language.
export function numberLocale(code: string): string {
  const language = isLanguage(code) ? code : FALLBACK_LANGUAGE;
  return `${language === "en" ? "en-US" : language}-u-nu-latn`;
}

// The same, with the Gregorian calendar: Thai would count the years of the Buddhist era.
export function dateLocale(code: string): string {
  const language = isLanguage(code) ? code : FALLBACK_LANGUAGE;
  return `${language === "en" ? "en-US" : language}-u-ca-gregory-nu-latn`;
}

// What stands between two sentences. The full stop of Chinese and of Japanese is as wide as a
// letter and holds its own space.
export function sentenceGap(code: string): string {
  return code === "zh-Hans" || code === "ja" ? "" : " ";
}

export function placeholdersOf(template: string): string[] {
  const names = new Set<string>();
  for (const match of String(template).matchAll(PLACEHOLDER)) {
    names.add(match[1]);
  }
  return [...names].sort();
}

// A value that stands in a sentence keeps its own direction. Without the two marks, a name that
// ends with a Latin letter and a number after it are drawn as one run in a sentence that reads
// from right to left, and the number moves into the name. A value is isolated when the page
// reads from right to left, or when the value itself has a letter of such a script.
const ISOLATE = "\u2068";
const END_OF_ISOLATE = "\u2069";
const RIGHT_TO_LEFT_LETTER =
  /[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFC\u{10800}-\u{10FFF}\u{1E800}-\u{1EFFF}]/u;

export function isolated(value: string | number, always = false): string {
  const text = String(value);
  if (text === "" || !(always || RIGHT_TO_LEFT_LETTER.test(text))) {
    return text;
  }
  return `${ISOLATE}${text}${END_OF_ISOLATE}`;
}

// A placeholder without a value stays as it is written.
export function fill(
  template: string,
  values: Values = {},
  { isolate = false }: { isolate?: boolean } = {},
): string {
  return String(template).replace(PLACEHOLDER, (whole, name: string) =>
    Object.hasOwn(values, name) ? isolated(values[name], isolate) : whole,
  );
}

export type Piece = { text: string } | { name: string };

// The text and the placeholders of a template in their order, for a sentence that holds elements.
// Each value has an element of its own there, and the element isolates it: bdi, or dir on a code.
export function piecesOf(template: string): Piece[] {
  const pieces: Piece[] = [];
  let end = 0;
  for (const match of String(template).matchAll(PLACEHOLDER)) {
    if (match.index > end) {
      pieces.push({ text: template.slice(end, match.index) });
    }
    pieces.push({ name: match[1] });
    end = match.index + match[0].length;
  }
  if (end < template.length) {
    pieces.push({ text: template.slice(end) });
  }
  return pieces;
}

export function pluralCategoriesOf(code: string): string[] {
  return new Intl.PluralRules(code).resolvedOptions().pluralCategories;
}

function entry(messages: Messages | null | undefined, key: string): string | null {
  if (messages && Object.hasOwn(messages, key)) {
    const value = messages[key];
    if (typeof value === "string" && value !== "") {
      return value;
    }
  }
  return null;
}

export interface Translator {
  readonly code: string;
  readonly dir: "ltr" | "rtl";
  has(key: string): boolean;
  /** The template of an entry as the file has it, for a sentence that holds elements. */
  template(key: string): string | null;
  t(key: string, values?: Values): string;
  plural(key: string, count: number, values?: Values): string;
  number(value: number, options?: Intl.NumberFormatOptions): string;
  date(value: Date, options?: Intl.DateTimeFormatOptions): string;
}

// A sentence comes from the language, then from the fallback, then is its own key.
export function createTranslator(
  code: string,
  messages: Messages = {},
  fallback: Messages = {},
): Translator {
  const language = isLanguage(code) ? code : FALLBACK_LANGUAGE;
  const rules = new Intl.PluralRules(language);
  const fallbackRules = new Intl.PluralRules(FALLBACK_LANGUAGE);
  const numbers = new Map<string, Intl.NumberFormat>();
  const dates = new Map<string, Intl.DateTimeFormat>();
  const isolate = directionOf(language) === "rtl";

  function template(key: string): string | null {
    return entry(messages, key) ?? entry(fallback, key);
  }

  function has(key: string): boolean {
    return template(key) !== null;
  }

  function t(key: string, values?: Values): string {
    const found = template(key);
    return found === null ? key : fill(found, values, { isolate });
  }

  // The form of the sentence for a count, with "other" where the language has no form for it.
  // The count is written as every other number of the page: grouped as the language does.
  function plural(key: string, count: number, values: Values = {}): string {
    const found =
      entry(messages, `${key}#${rules.select(count)}`) ??
      entry(messages, `${key}#other`) ??
      entry(fallback, `${key}#${fallbackRules.select(count)}`) ??
      entry(fallback, `${key}#other`);
    return found === null ? key : fill(found, { count: number(count), ...values }, { isolate });
  }

  function number(value: number, options: Intl.NumberFormatOptions = {}): string {
    const name = JSON.stringify(options);
    let format = numbers.get(name);
    if (!format) {
      format = new Intl.NumberFormat(numberLocale(language), options);
      numbers.set(name, format);
    }
    return format.format(value);
  }

  function date(value: Date, options: Intl.DateTimeFormatOptions = {}): string {
    const name = JSON.stringify(options);
    let format = dates.get(name);
    if (!format) {
      format = new Intl.DateTimeFormat(dateLocale(language), options);
      dates.set(name, format);
    }
    return format.format(value);
  }

  return Object.freeze({
    code: language,
    dir: directionOf(language),
    has,
    template,
    t,
    plural,
    number,
    date,
  });
}
