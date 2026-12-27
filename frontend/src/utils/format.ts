export function clampQualityScore(score: number): number {
  return Math.min(100, Math.max(0, score));
}

export function formatQualityScore(score: number): string {
  return clampQualityScore(score).toFixed(1).replace(/\.0$/, "");
}

export function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(date);
}

export function describeRun(run: {
  created_at: string;
  software_version: string | null;
}): string {
  const date = new Date(run.created_at);
  const time = Number.isNaN(date.getTime())
    ? run.created_at
    : `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
  return `Run at ${time}, software version ${run.software_version ?? "not recorded"}`;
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
