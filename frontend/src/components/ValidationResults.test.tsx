import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ValidationResult } from "../types/api";
import { ValidationResults } from "./ValidationResults";

const result: ValidationResult = {
  id: "validation-1",
  filename: "register.csv",
  created_at: "2026-12-26T14:05:59.123456Z",
  software_version: "0.1.9",
  quality_score: 100,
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

function show(shown: ValidationResult) {
  render(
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
});
