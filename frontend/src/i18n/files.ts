// Where the language files are, and how the page reads one.
import type { Messages } from "./i18n";

// The build gives each language file an address that changes with its content, so a browser
// never keeps an old file under a new page. English is not among them: it is part of the script.
const BUILT = import.meta.glob<string>(["../locales/*.json", "!../locales/en.json"], {
  query: "?url",
  import: "default",
  eager: true,
});

/**
 * The address of the file of a language. A language of the selector whose file is not in the
 * build is asked for under its plain name, which the server answers with 404.
 */
export function languageAddress(code: string): string {
  return BUILT[`../locales/${code}.json`] ?? `${import.meta.env.BASE_URL}assets/${code}.json`;
}

/** Whether what was read is a list of sentences: at least one entry, and each one a text. */
function isMessages(value: unknown): value is Messages {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const entries = Object.values(value);
  return entries.length > 0 && entries.every((entry) => typeof entry === "string");
}

/**
 * The sentences of a language, from its file on this server. Nothing else is sent for it.
 * A file that failed is not kept, so the next choice of the language asks for it again.
 */
export async function readLanguage(code: string): Promise<Messages> {
  const response = await fetch(languageAddress(code), {
    headers: { Accept: "application/json" },
  });
  const sentences: unknown = response.ok ? await response.json() : null;
  if (!isMessages(sentences)) {
    throw new Error(code);
  }
  return sentences;
}
