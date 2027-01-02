// The choice of the language on the page: what is drawn, what is kept and what is asked for.
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentType, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

interface Parts {
  LanguageProvider: ComponentType<{ children: ReactNode }>;
  LanguageSelect: ComponentType;
  useLanguage: () => { code: string; t(key: string): string };
}

// The modules are loaded inside each test, so a test fails on its own when one is missing.
const PROVIDER = "./LanguageProvider";
const SELECT = "./LanguageSelect";
const LANGUAGE = "./language";

async function load(): Promise<Parts> {
  const [provider, select, language] = await Promise.all([
    import(/* @vite-ignore */ PROVIDER),
    import(/* @vite-ignore */ SELECT),
    import(/* @vite-ignore */ LANGUAGE),
  ]);
  return {
    LanguageProvider: provider.LanguageProvider,
    LanguageSelect: select.LanguageSelect,
    useLanguage: language.useLanguage,
  };
}

const CODES = ["en", "es", "zh-Hans", "ar", "de", "hi", "th", "pl", "fr", "ru", "ja"];
const STORAGE_KEY = "eav_language";
const UNAVAILABLE = "This language could not be loaded.";

// A language for the tests: the English sentences between two marks, with its own code.
function sentences(code: string): Record<string, string> {
  return {
    "document.title": `[${code}] Electrical Asset Validator`,
    "language.label": `[${code}] Language`,
    "language.unavailable": `[${code}] ${UNAVAILABLE}`,
  };
}

/** The language whose file an address names: es.json, or es with the mark of a build. */
function languageOf(address: string): string | null {
  const name = address.split("/").pop() ?? "";
  if (!name.endsWith(".json")) return null;
  return (
    CODES.filter((code) => name === `${code}.json` || name.startsWith(`${code}-`)).sort(
      (one, other) => other.length - one.length,
    )[0] ?? null
  );
}

type Answer = (code: string) => Response | Promise<Response>;

function served(code: string): Response {
  return new Response(JSON.stringify(sentences(code)), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

/** Answer the requests for language files, and keep which languages were asked for. */
function stubFiles(answer: Answer = served): string[] {
  const asked: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const code = languageOf(String(input));
      if (code === null) throw new Error(`Not a language file: ${String(input)}`);
      asked.push(code);
      return answer(code);
    }),
  );
  return asked;
}

async function show(): Promise<void> {
  const { LanguageProvider, LanguageSelect, useLanguage } = await load();
  function Page() {
    const language = useLanguage();
    return (
      <main>
        <LanguageSelect />
        <p data-testid="sentence">{language.t("language.label")}</p>
        <input aria-label="typed" />
      </main>
    );
  }
  render(
    <LanguageProvider>
      <Page />
    </LanguageProvider>,
  );
}

const selector = () => screen.getByRole("combobox") as HTMLSelectElement;

beforeEach(() => {
  window.localStorage.clear();
  window.history.replaceState({}, "", "/");
  document.documentElement.lang = "en";
  document.documentElement.removeAttribute("dir");
  document.title = "Electrical Asset Validator";
});

describe("the language of the page", () => {
  it("is English at once when nothing else is chosen, and asks for no file", async () => {
    const asked = stubFiles();
    await show();

    expect(screen.getByTestId("sentence")).toHaveTextContent("Language");
    expect(selector()).toHaveValue("en");
    expect(document.documentElement.lang).toBe("en");
    expect(document.documentElement.dir).toBe("ltr");
    expect(document.title).toBe("Electrical Asset Validator");
    expect(asked).toEqual([]);
  });

  it("has a selector with a label and the eleven languages, each under its own name", async () => {
    stubFiles();
    await show();

    const select = screen.getByLabelText("Language");
    expect(select).toBe(selector());
    const options = [...selector().options];
    expect(options.map((option) => [option.value, option.lang, option.textContent])).toEqual([
      ["en", "en", "English"],
      ["es", "es", "Español"],
      ["zh-Hans", "zh-Hans", "简体中文"],
      ["ar", "ar", "العربية"],
      ["de", "de", "Deutsch"],
      ["hi", "hi", "हिन्दी"],
      ["th", "th", "ไทย"],
      ["pl", "pl", "Polski"],
      ["fr", "fr", "Français"],
      ["ru", "ru", "Русский"],
      ["ja", "ja", "日本語"],
    ]);
  });

  it("writes every sentence again in the chosen language and keeps what was typed", async () => {
    const asked = stubFiles();
    const user = userEvent.setup();
    await show();
    await user.type(screen.getByLabelText("typed"), "MCC");

    await user.selectOptions(selector(), "ar");

    await waitFor(() => expect(screen.getByTestId("sentence")).toHaveTextContent("[ar] Language"));
    expect(asked).toEqual(["ar"]);
    expect(document.documentElement.lang).toBe("ar");
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.title).toBe("[ar] Electrical Asset Validator");
    expect(selector()).toHaveValue("ar");
    expect(screen.getByLabelText("[ar] Language")).toBe(selector());
    // The page was not drawn anew: the field has its text and the selector has the focus.
    expect(screen.getByLabelText("typed")).toHaveValue("MCC");
    expect(selector()).toHaveFocus();

    await user.selectOptions(selector(), "en");
    expect(screen.getByTestId("sentence")).toHaveTextContent("Language");
    expect(document.documentElement.dir).toBe("ltr");
    expect(screen.getByLabelText("typed")).toHaveValue("MCC");
  });

  it("keeps a choice for the next load, and the address wins over it", async () => {
    const asked = stubFiles();
    const user = userEvent.setup();
    await show();
    await user.selectOptions(selector(), "de");
    await waitFor(() => expect(document.documentElement.lang).toBe("de"));
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("de");

    // A language of the address is used and is not kept in place of the choice.
    document.body.innerHTML = "";
    window.history.replaceState({}, "", "/?lang=th");
    await show();
    await waitFor(() => expect(document.documentElement.lang).toBe("th"));
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("de");
    expect(asked).toEqual(["de", "th"]);
  });

  it("draws nothing of the page before the file of the language of the load is there", async () => {
    let release: (answer: Response) => void = () => undefined;
    const held = new Promise<Response>((resolve) => {
      release = resolve;
    });
    stubFiles(() => held);
    window.localStorage.setItem(STORAGE_KEY, "es");
    await show();

    // No control can be used and no English sentence shows while the file is on its way.
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.queryByTestId("sentence")).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(document.body).toHaveTextContent("");

    release(served("es"));
    expect(await screen.findByTestId("sentence")).toHaveTextContent("[es] Language");
    expect(selector()).toHaveValue("es");
    expect(document.documentElement.lang).toBe("es");
  });

  it.each([
    ["answers 404", () => new Response("Not found", { status: 404 })],
    ["is not JSON", () => new Response("<!doctype html><title>x</title>", { status: 200 })],
    ["is a list", () => new Response("[]", { status: 200 })],
    ["has no sentence", () => new Response("{}", { status: 200 })],
    [
      "has a value that is no sentence",
      () => new Response('{"language.label": "Język", "hero.title": null}', { status: 200 }),
    ],
    [
      "fails as a request",
      () => {
        throw new TypeError("Failed to fetch");
      },
    ],
  ])("stays in the language in use when a file %s, and asks again", async (_, broken) => {
    let answer: Answer = broken;
    const asked = stubFiles((code) => (code === "pl" ? answer(code) : served(code)));
    const user = userEvent.setup();
    await show();
    await user.selectOptions(selector(), "de");
    await waitFor(() => expect(document.documentElement.lang).toBe("de"));

    await user.selectOptions(selector(), "pl");

    // The page says so in the language in use, and the selector is back on that language.
    expect(await screen.findByRole("status")).toHaveTextContent(`[de] ${UNAVAILABLE}`);
    expect(selector()).toHaveValue("de");
    expect(screen.getByTestId("sentence")).toHaveTextContent("[de] Language");
    expect(document.documentElement.lang).toBe("de");
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("de");

    // The next choice asks for the file again, and the sentence goes.
    answer = served;
    await user.selectOptions(selector(), "pl");
    await waitFor(() => expect(document.documentElement.lang).toBe("pl"));
    expect(asked).toEqual(["de", "pl", "pl"]);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("pl");
  });

  it("is English when the file of the language of the load cannot be read", async () => {
    stubFiles(() => new Response("", { status: 404 }));
    window.history.replaceState({}, "", "/?lang=hi");
    await show();

    expect(await screen.findByRole("status")).toHaveTextContent(UNAVAILABLE);
    expect(screen.getByTestId("sentence")).toHaveTextContent("Language");
    expect(selector()).toHaveValue("en");
    expect(document.documentElement.lang).toBe("en");
    expect(window.localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it("uses the language of the browser when nothing is chosen", async () => {
    stubFiles();
    vi.spyOn(window.navigator, "languages", "get").mockReturnValue(["it-IT", "zh-TW", "de"]);
    await show();

    await waitFor(() => expect(document.documentElement.lang).toBe("zh-Hans"));
    expect(selector()).toHaveValue("zh-Hans");
    expect(window.localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it("sends nothing but the request for the file", async () => {
    stubFiles();
    const user = userEvent.setup();
    await show();
    await user.selectOptions(selector(), "es");
    await waitFor(() => expect(document.documentElement.lang).toBe("es"));

    const calls = vi.mocked(fetch).mock.calls;
    expect(calls).toHaveLength(1);
    const [address, options] = calls[0];
    expect(String(address)).not.toMatch(/\?|api/);
    expect(options?.method ?? "GET").toBe("GET");
    expect(options?.body).toBeUndefined();
  });
});

describe("a component without the provider", () => {
  it("writes in English and draws no selector", async () => {
    const { LanguageSelect, useLanguage } = await load();
    function Page() {
      return <p data-testid="sentence">{useLanguage().t("language.label")}</p>;
    }
    render(
      <>
        <LanguageSelect />
        <Page />
      </>,
    );

    expect(screen.getByTestId("sentence")).toHaveTextContent("Language");
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });
});
