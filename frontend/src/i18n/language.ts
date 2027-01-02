// The language of the page as the components use it: the sentences of the English file give
// the type of every key, so a key that the file does not have does not compile.
import { createContext, useContext } from "react";
import { ApiError } from "../api/client";
import english from "../locales/en.json";
import {
  FALLBACK_LANGUAGE,
  createTranslator,
  isolated,
  piecesOf,
  sentenceGap,
  type Piece,
  type Translator,
} from "./i18n";

type Key = keyof typeof english;
type BaseOf<K> = K extends `${infer Base}#${string}` ? Base : never;
/** An entry that is one sentence. */
export type TextKey = Exclude<Key, `${string}#${string}`>;
/** An entry for a count, written once for each plural form of a language. */
export type CountKey = BaseOf<Key>;

/**
 * A value of a sentence. A list is written with the separator of the language, which the
 * entry list.pair gives, or another entry where a list has its own.
 */
export type SaidValue =
  | string
  | number
  | readonly (string | Said)[]
  | { readonly items: readonly (string | Said)[]; readonly pair: TextKey };
type SaidValues = Readonly<Record<string, SaidValue>>;

/**
 * A sentence that the page keeps, as its key and its values and not as text, so that it is
 * written again when the language changes. An error is kept as it was thrown.
 */
export type Said =
  | { readonly key: TextKey; readonly values?: SaidValues }
  | { readonly count: CountKey; readonly n: number; readonly values?: SaidValues }
  | { readonly error: unknown };

/** What the page says about an error: its own sentences, and the one of the server. */
export interface ErrorParts {
  /** What kind of refusal it is, in the language of the page. Left out in English. */
  heading: string | null;
  /** The sentence of the server, as received. It is English. */
  received: string | null;
  /** The sentence of the page, when the server gave none. */
  own: string | null;
}

export interface PageLanguage {
  readonly code: string;
  readonly dir: "ltr" | "rtl";
  /** What stands between two sentences that are written one after the other. */
  readonly gap: string;
  t(key: TextKey, values?: SaidValues): string;
  plural(key: CountKey, count: number, values?: SaidValues): string;
  number(value: number, options?: Intl.NumberFormatOptions): string;
  date(value: Date, options?: Intl.DateTimeFormatOptions): string;
  /** Names or values in a row, with the separator that the entry gives. */
  list(items: readonly (string | Said)[], pair?: TextKey): string;
  say(said: Said): string;
  /** The text and the placeholders of a sentence in their order, where a value is an element. */
  pieces(key: TextKey): Piece[];
  errorParts(error: unknown): ErrorParts;
}

// The API names a refusal by its status alone, and for panel types by the field as well.
const REFUSALS: Readonly<Record<number, TextKey>> = {
  400: "refusal.400",
  401: "refusal.401",
  404: "refusal.404",
  409: "refusal.409",
  413: "refusal.413",
  422: "refusal.422",
};

function refusedField(error: ApiError): unknown {
  const answer = error.details;
  return typeof answer === "object" && answer !== null && "field" in answer
    ? answer.field
    : null;
}

export function pageLanguage(translator: Translator): PageLanguage {
  const isolate = translator.dir === "rtl";
  const gap = sentenceGap(translator.code);

  function list(items: readonly (string | Said)[], pair: TextKey = "list.pair"): string {
    // The entry is "{first}, {rest}": what stands between the two is the separator.
    const between = piecesOf(translator.template(pair) ?? "")
      .map((piece) => ("text" in piece ? piece.text : ""))
      .join("");
    return items
      .map((item) => (typeof item === "string" ? isolated(item, isolate) : say(item)))
      .join(between);
  }

  function filled(values: SaidValues | undefined): Record<string, string | number> {
    const plain: Record<string, string | number> = {};
    for (const [name, value] of Object.entries(values ?? {})) {
      if (typeof value === "string" || typeof value === "number") plain[name] = value;
      else if ("items" in value) plain[name] = list(value.items, value.pair);
      else plain[name] = list(value);
    }
    return plain;
  }

  function t(key: TextKey, values?: SaidValues): string {
    return translator.t(key, filled(values));
  }

  function plural(key: CountKey, count: number, values?: SaidValues): string {
    return translator.plural(key, count, filled(values));
  }

  function errorParts(error: unknown): ErrorParts {
    if (error instanceof ApiError) {
      const key =
        error.status === 422 && refusedField(error) === "panel_types"
          ? "refusal.422.panel_types"
          : REFUSALS[error.status];
      const status = t("error.status", { status: error.status });
      const silent = error.detail === null;
      // A status without a sentence of its own is named, once.
      const heading = key ? t(key) : silent ? null : status;
      return {
        // In English the sentence of the server says it already.
        heading: translator.code === FALLBACK_LANGUAGE ? null : heading,
        received: error.detail,
        own: silent ? status : null,
      };
    }
    const own = error instanceof TypeError ? t("error.unreachable") : t("error.unknown");
    return { heading: null, received: null, own };
  }

  function say(said: Said): string {
    if ("key" in said) return t(said.key, said.values);
    if ("count" in said) return plural(said.count, said.n, said.values);
    const { heading, received, own } = errorParts(said.error);
    return [heading, received === null ? null : isolated(received, isolate), own]
      .filter((part) => part !== null)
      .join(gap);
  }

  return Object.freeze({
    code: translator.code,
    dir: translator.dir,
    gap,
    t,
    plural,
    number: translator.number,
    date: translator.date,
    list,
    say,
    pieces: (key: TextKey) => piecesOf(translator.template(key) ?? ""),
    errorParts,
  });
}

/** English is part of the script, so the page always has a language to write in. */
export const ENGLISH = pageLanguage(createTranslator(FALLBACK_LANGUAGE, english, english));

export interface LanguageChoice {
  /** The language the page is written in. */
  readonly language: PageLanguage;
  /** The language whose file is on its way, or null. */
  readonly pending: string | null;
  /** Whether the file of the last choice could not be read. */
  readonly unavailable: boolean;
  /** Puts the page in a language. Null where nothing holds the choice: no selector is drawn. */
  readonly choose: ((code: string) => void) | null;
}

// Without a provider above it, a component writes in English and offers no choice.
export const LanguageContext = createContext<LanguageChoice>({
  language: ENGLISH,
  pending: null,
  unavailable: false,
  choose: null,
});

/** The language of the page, for a component that writes text. */
export function useLanguage(): PageLanguage {
  return useContext(LanguageContext).language;
}

/** The choice of the language, for the selector. */
export function useLanguageChoice(): LanguageChoice {
  return useContext(LanguageContext);
}
