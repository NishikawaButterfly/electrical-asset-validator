// What the page writes in another language than English, apart from the choice of it.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import { IssueTable } from "../components/IssueTable";
import type { ValidationIssue } from "../types/api";

// The modules are loaded inside each test, so a test fails on its own when one is missing.
const LOGIC = "./i18n";
const LANGUAGE = "./language";

const GERMAN = {
  "error.status": "Die Anfrage ist mit dem Status {status} fehlgeschlagen.",
  "refusal.413": "Die Datei ist zu groß.",
  "severity.error": "Fehler",
  "severity.warning": "Warnung",
  "findings.search.placeholder": "Suchen",
};

async function german() {
  const [logic, language] = await Promise.all([
    import(/* @vite-ignore */ LOGIC),
    import(/* @vite-ignore */ LANGUAGE),
  ]);
  return {
    LanguageContext: language.LanguageContext,
    ENGLISH: language.ENGLISH,
    page: language.pageLanguage(logic.createTranslator("de", GERMAN, {})),
  };
}

// The constructor of the error took an English sentence before the page had languages.
const refusal = (detail: string, status: number) => new ApiError(detail, status);

const issue: ValidationIssue = {
  id: 1,
  severity: "error",
  rule: "REQUIRED_FIELD",
  row: 7,
  asset_tag: "PDU-A-01",
  field: "asset_name",
  value: null,
  message: "The name is missing.",
  suggestion: null,
};

describe("a refusal on a page in another language", () => {
  it("has a heading of the page before the sentence of the server", async () => {
    const { page } = await german();
    expect(page.errorParts(refusal("The file is over the limit.", 413))).toEqual({
      heading: "Die Datei ist zu groß.",
      received: "The file is over the limit.",
      own: null,
    });
  });

  it("names the status where the page has no heading for it", async () => {
    const { page, ENGLISH } = await german();
    const error = refusal("The database is busy.", 500);
    expect(page.errorParts(error)).toEqual({
      heading: "Die Anfrage ist mit dem Status 500 fehlgeschlagen.",
      received: "The database is busy.",
      own: null,
    });
    // In English the sentence of the server stands alone, and without one the status is told once.
    expect(ENGLISH.errorParts(error).heading).toBeNull();
    const silent = new ApiError(null as never, 500);
    expect(page.errorParts(silent)).toEqual({
      heading: null,
      received: null,
      own: "Die Anfrage ist mit dem Status 500 fehlgeschlagen.",
    });
  });
});

describe("the search of the findings", () => {
  it("finds a severity by the word that the page shows", async () => {
    const { LanguageContext, page } = await german();
    const user = userEvent.setup();
    const warning = { ...issue, id: 2, severity: "warning", rule: "DUPLICATE" } as const;
    render(
      <LanguageContext.Provider
        value={{ language: page, pending: null, unavailable: false, choose: null }}
      >
        <IssueTable issueCount={2} issues={[issue, warning]} issuesTruncated={false} />
      </LanguageContext.Provider>,
    );
    const search = screen.getByPlaceholderText("Suchen");
    const rules = () => screen.queryAllByText(/^(REQUIRED_FIELD|DUPLICATE)$/);
    expect(rules()).toHaveLength(2);

    await user.type(search, "warnung");
    expect(rules().map((rule) => rule.textContent)).toEqual(["DUPLICATE"]);

    // The code of the API is found as before: the reports show it.
    await user.clear(search);
    await user.type(search, "warning");
    expect(rules().map((rule) => rule.textContent)).toEqual(["DUPLICATE"]);
  });
});
