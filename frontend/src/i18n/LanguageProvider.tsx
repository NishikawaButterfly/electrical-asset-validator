import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import english from "../locales/en.json";
import { readLanguage } from "./files";
import {
  FALLBACK_LANGUAGE,
  chooseLanguage,
  createTranslator,
  readStoredLanguage,
  storeLanguage,
  type Messages,
} from "./i18n";
import { ENGLISH, LanguageContext, pageLanguage, type PageLanguage } from "./language";

interface State {
  language: PageLanguage;
  pending: string | null;
  unavailable: boolean;
  /** Whether the page may be drawn: the language of the load has arrived or failed. */
  drawn: boolean;
}

function browserStorage(): Storage {
  return window.localStorage;
}

// The address first, then the stored choice, then the languages of the browser, then English.
function languageOfTheLoad(): string {
  return chooseLanguage({
    search: window.location.search,
    stored: readStoredLanguage(browserStorage),
    preferred: navigator.languages,
  });
}

function written(code: string, sentences: Messages): PageLanguage {
  return pageLanguage(createTranslator(code, sentences, english));
}

/**
 * Holds the language of the page for everything below it, and writes it on the document.
 *
 * English is part of the script, so the page can always be written. On a load in another
 * language nothing is drawn until the file of that language has arrived or failed: no control
 * can be used before its text is there, and no English shows first. A file that cannot be read
 * leaves the page in the language in use and says so.
 */
export function LanguageProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>(() => {
    const code = languageOfTheLoad();
    const isEnglish = code === FALLBACK_LANGUAGE;
    return {
      language: ENGLISH,
      pending: isEnglish ? null : code,
      unavailable: false,
      drawn: isEnglish,
    };
  });
  // Only the answer to the last choice counts.
  const requests = useRef(0);
  const files = useRef(new Map<string, Messages>());

  const put = useCallback(async (code: string, store: boolean) => {
    const request = ++requests.current;
    let sentences: Messages | null = code === FALLBACK_LANGUAGE ? english : null;
    if (sentences === null) {
      setState((current) => ({ ...current, pending: code }));
      try {
        sentences = files.current.get(code) ?? (await readLanguage(code));
        files.current.set(code, sentences);
      } catch {
        sentences = null;
      }
    }
    if (request !== requests.current) return;
    const language = sentences === null ? null : written(code, sentences);
    setState((current) => ({
      language: language ?? current.language,
      pending: null,
      unavailable: language === null,
      drawn: true,
    }));
    // A choice that failed is not kept.
    if (language !== null && store) storeLanguage(browserStorage, code);
  }, []);

  const firstCode = useRef(state.pending);
  useEffect(() => {
    if (firstCode.current !== null) void put(firstCode.current, false);
  }, [put]);

  const { language } = state;
  useEffect(() => {
    document.documentElement.lang = language.code;
    document.documentElement.dir = language.dir;
    document.title = language.t("document.title");
  }, [language]);

  const choice = useMemo(
    () => ({
      language: state.language,
      pending: state.pending,
      unavailable: state.unavailable,
      choose: (code: string) => void put(code, true),
    }),
    [state.language, state.pending, state.unavailable, put],
  );

  return (
    <LanguageContext.Provider value={choice}>
      {state.drawn ? children : null}
    </LanguageContext.Provider>
  );
}
