import { ENGLISH, type PageLanguage } from "../i18n/language";

// Each function writes in the language it is given. Without one it writes in English.

export function clampQualityScore(score: number): number {
  return Math.min(100, Math.max(0, score));
}

/** The score with at most one decimal, as the language of the page writes a number. */
export function formatQualityScore(
  score: number,
  language: PageLanguage = ENGLISH,
): string {
  return language.number(clampQualityScore(score), { maximumFractionDigits: 1 });
}

/** The size of a file. The symbols of the units are the same in every language. */
export function formatBytes(bytes: number, language: PageLanguage = ENGLISH): string {
  const tenths = { minimumFractionDigits: 1, maximumFractionDigits: 1 };
  if (bytes < 1024) return `${language.number(bytes)} B`;
  if (bytes < 1024 * 1024) return `${language.number(bytes / 1024, tenths)} KB`;
  return `${language.number(bytes / (1024 * 1024), tenths)} MB`;
}

/** A date and a time in the time of the reader, as the language of the page writes them. */
export function formatDate(value: string, language: PageLanguage = ENGLISH): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : language.date(date, { dateStyle: "medium", timeStyle: "short" });
}

/** The time of a run in UTC, as the PDF report has it, and the version that made it. */
export function describeRun(
  run: {
    created_at: string;
    software_version: string | null;
  },
  language: PageLanguage = ENGLISH,
): string {
  const date = new Date(run.created_at);
  const time = Number.isNaN(date.getTime())
    ? run.created_at
    : `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
  return run.software_version === null
    ? language.t("run.described.unversioned", { time })
    : language.t("run.described", { time, version: run.software_version });
}

const SHORT_ESCAPES: Record<string, string> = {
  "\t": "\\t",
  "\n": "\\n",
  "\r": "\\r",
};

function escaped(character: string): string {
  if (character in SHORT_ESCAPES) return SHORT_ESCAPES[character];
  const code = (character.codePointAt(0) ?? 0).toString(16);
  if (code.length <= 2) return `\\x${code.padStart(2, "0")}`;
  if (code.length <= 4) return `\\u${code.padStart(4, "0")}`;
  return `\\U${code.padStart(8, "0")}`;
}

/**
 * Write what would not be seen in a text as its escape, as the reports do:
 * the control and format characters, and every space but the common one.
 */
export function visible(text: string): string {
  return text.replace(/[\p{C}\p{Z}]/gu, (character) =>
    character === " " ? character : escaped(character),
  );
}
