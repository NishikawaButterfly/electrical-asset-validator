import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { IssueSeverity, ValidationIssue, ValidationResult } from "../types/api";
import { ValidationResults } from "./ValidationResults";

const result = {
  id: "validation-1",
  filename: "register.csv",
  created_at: "2026-12-26T14:05:59.123456Z",
  software_version: "0.1.9",
  quality_score: 100,
  can_be_accepted: true,
  metrics: {
    total_rows: 1,
    valid_rows: 1,
    issue_count: 0,
    returned_issue_count: 0,
    issues_truncated: false,
    error_count: 0,
    warning_count: 0,
    info_count: 0,
  },
  issues: [],
  download_urls: { excel: "/report.xlsx", pdf: "/report.pdf" },
};

function finding(id: number, severity: IssueSeverity): ValidationIssue {
  return {
    id,
    severity,
    rule: "A_RULE",
    row: id + 2,
    asset_tag: null,
    field: null,
    value: null,
    message: `The message of finding ${id}.`,
    suggestion: null,
  };
}

/** A result with that many findings, of which the list can hold fewer errors. */
function resultWith(
  errors: number,
  warnings: number,
  { score = 100, listed = errors }: { score?: number; listed?: number } = {},
) {
  const issues = [
    ...Array.from({ length: listed }, (_, index) => finding(index, "error")),
    ...Array.from({ length: warnings }, (_, index) => finding(listed + index, "warning")),
  ];
  return {
    ...result,
    quality_score: score,
    can_be_accepted: errors === 0,
    metrics: {
      ...result.metrics,
      issue_count: errors + warnings,
      returned_issue_count: issues.length,
      issues_truncated: listed < errors,
      error_count: errors,
      warning_count: warnings,
    },
    issues,
  };
}

const CUT = /The list of findings is cut/;
const BANDS = /Excellent|^Good$|Needs attention|Action required/;

function show(shown: ValidationResult) {
  return render(
    <ValidationResults
      downloadError={null}
      downloading={null}
      onDownload={vi.fn()}
      result={shown}
    />,
  );
}

describe("ValidationResults", () => {
  it("names the run as the PDF report does, in UTC and with its version", () => {
    show(result);

    expect(
      screen.getByText("Run at 2026-12-26 14:05 UTC, software version 0.1.9"),
    ).toBeInTheDocument();
  });

  it("says that the version of an earlier run is not recorded", () => {
    show({ ...result, software_version: null });

    expect(
      screen.getByText(
        "Run at 2026-12-26 14:05 UTC, software version not recorded",
      ),
    ).toBeInTheDocument();
  });

  it("says before the score that a register with an error cannot be accepted", () => {
    show(resultWith(1, 0, { score: 99.9 }));

    const decision = screen.getByRole("heading", { name: "Cannot be accepted" });
    expect(
      screen.getByText("The rules found 1 error. Correct it and validate the file again."),
    ).toBeInTheDocument();
    const score = screen.getByLabelText("Quality score: 99.9 out of 100");
    expect(decision.compareDocumentPosition(score)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(
      screen.getByText(
        "A measure of quality over all rows. It does not decide whether the register can be accepted.",
      ),
    ).toBeInTheDocument();
  });

  it.each([
    [0, 0, 100],
    [0, 40, 76],
    [0, 90, 55],
    [1, 0, 99.9],
    [30, 0, 12],
  ])("gives no word and one colour to a score (%i errors, %i warnings, %d)", (errors, warnings, score) => {
    const { container } = show(resultWith(errors, warnings, { score }));

    expect(screen.getByRole("heading", { level: 3 })).toHaveTextContent(
      errors === 0 ? "Can be accepted" : "Cannot be accepted",
    );
    expect(screen.queryByText(BANDS)).not.toBeInTheDocument();
    expect(container.querySelector(".score-card")).toHaveAttribute("class", "score-card");
  });

  it.each([
    [1, 0, "Cannot be accepted", "The rules found 1 error. Correct it and validate the file again."],
    [
      1234,
      3,
      "Cannot be accepted",
      "The rules found 1,234 errors. Correct them and validate the file again.",
    ],
    [
      0,
      1,
      "Can be accepted",
      "The rules found no error and 1 warning. Review it before you accept the register.",
    ],
    [
      0,
      5,
      "Can be accepted",
      "The rules found no error and 5 warnings. Review them before you accept the register.",
    ],
    [
      0,
      0,
      "Can be accepted",
      "The rules found no error and no warning. This does not prove that the register is right.",
    ],
  ])("says what the decision rests on (%i errors, %i warnings)", (errors, warnings, name, text) => {
    show(resultWith(errors, warnings));

    expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    expect(screen.getByText(text)).toBeInTheDocument();
  });

  it("gives an error, a warning and a clean register a look and an icon each", () => {
    const looks = [resultWith(1, 2), resultWith(0, 2), resultWith(0, 0)].map((shown) => {
      const { container, unmount } = show(shown);
      const decision = container.querySelector(".decision");
      const seen = {
        look: decision?.getAttribute("class"),
        icon: decision?.querySelector("svg")?.innerHTML,
      };
      unmount();
      return seen;
    });

    expect(looks.map(({ look }) => look)).toEqual([
      "decision decision--error",
      "decision decision--warning",
      "decision decision--success",
    ]);
    // Without colour the icons tell them apart.
    expect(new Set(looks.map(({ icon }) => icon)).size).toBe(3);
  });

  // No answer is like these two: only a page that works the decision out shows another one.
  it.each([
    [false, 0, "Cannot be accepted", "decision decision--error"],
    [true, 1, "Can be accepted", "decision decision--success"],
  ])("shows the decision that the API states and does not work it out (%s, %i errors)", (canBeAccepted, errors, name, look) => {
    const stated = { ...resultWith(errors, 0), can_be_accepted: canBeAccepted };
    const { container } = show(stated);

    expect(screen.getByRole("heading", { level: 3 })).toHaveTextContent(name);
    expect(container.querySelector(".decision")).toHaveAttribute("class", look);
  });

  it("says of a cut list how many errors were found and how many are listed", () => {
    show(resultWith(12000, 2, { listed: 7 }));

    expect(
      screen.getByText("The list of findings is cut. Errors found: 12,000. Errors listed: 7."),
    ).toBeInTheDocument();
  });

  it("says nothing of a cut for a whole list", () => {
    show(resultWith(12, 2));

    expect(screen.getByRole("heading", { name: "Cannot be accepted" })).toBeInTheDocument();
    expect(screen.queryByText(CUT)).not.toBeInTheDocument();
  });
});
