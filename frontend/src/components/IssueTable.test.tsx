import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ValidationIssue } from "../types/api";
import { IssueTable } from "./IssueTable";
import "../styles.css";

const issues: ValidationIssue[] = [
  {
    id: 1,
    severity: "error",
    rule: "required_asset_tag",
    row: 7,
    asset_tag: null,
    field: "asset_tag",
    value: null,
    message: "Asset tag is missing.",
    suggestion: "Provide a unique asset tag.",
  },
  {
    id: 2,
    severity: "warning",
    rule: "duplicate_circuit",
    row: 12,
    asset_tag: "PDU-A-01",
    field: "circuit",
    value: "C-07",
    message: "Circuit name is duplicated.",
    suggestion: "Confirm the circuit assignment.",
  },
];

function showValue(rule: string, value: string | null) {
  const issue = { ...issues[1], rule, value };
  render(<IssueTable issueCount={1} issues={[issue]} issuesTruncated={false} />);
  const column = screen
    .getAllByRole("columnheader")
    .findIndex((header) => header.textContent === "Value");
  return screen.getAllByRole("cell")[column];
}

describe("IssueTable", () => {
  it("shows the value that a finding objects to, with its spaces", () => {
    const cell = showValue("INVALID_NUMBER", "400   V");

    expect(cell.textContent).toBe("400   V");
    expect(getComputedStyle(cell.firstElementChild!).whiteSpace).toBe(
      "pre-wrap",
    );
  });

  it.each([
    ["REQUIRED_FIELD", "no value"],
    ["FINDING_LIMIT_REACHED", "no value"],
    // A finding of a run made before the value was stored.
    ["INVALID_NUMBER", "not recorded"],
  ])("says what the absence of a value means for %s", (rule, text) => {
    const cell = showValue(rule, null);

    expect(cell.textContent).toBe(text);
    // A cell of the register can hold the same words.
    expect(cell.querySelector("em")).not.toBeNull();
  });

  it("breaks a word of a message or a suggestion that is wider than its column", () => {
    // A finding can quote 64 characters of a cell without a space.
    const word = "T".repeat(64);
    const issue = { ...issues[1], message: `'${word}…' cannot be named.`, suggestion: word };
    render(<IssueTable issueCount={1} issues={[issue]} issuesTruncated={false} />);
    const headers = screen.getAllByRole("columnheader").map((header) => header.textContent);
    const cells = screen.getAllByRole("cell");

    for (const column of ["Message", "Suggestion"]) {
      expect(getComputedStyle(cells[headers.indexOf(column)]).overflowWrap).toBe("anywhere");
    }
  });

  it("does not mark a value that reads like its absence", () => {
    const cell = showValue("INVALID_NUMBER", "not recorded");

    expect(cell.textContent).toBe("not recorded");
    expect(cell.querySelector("em")).toBeNull();
  });

  it("finds a finding by its value", async () => {
    const user = userEvent.setup();
    const found = { ...issues[1], id: 3, rule: "INVALID_NUMBER", value: "400 V" };
    render(
      <IssueTable
        issueCount={3}
        issues={[...issues, found]}
        issuesTruncated={false}
      />,
    );

    await user.type(
      screen.getByRole("searchbox", { name: "Search validation issues" }),
      "400 v",
    );
    expect(screen.getByText("INVALID_NUMBER")).toBeInTheDocument();
    expect(screen.queryByText("duplicate_circuit")).not.toBeInTheDocument();
  });

  it("filters findings by severity and search text", async () => {
    const user = userEvent.setup();
    render(
      <IssueTable
        issueCount={issues.length}
        issues={issues}
        issuesTruncated={false}
      />,
    );

    expect(screen.getByText("required_asset_tag")).toBeInTheDocument();
    expect(screen.getByText("duplicate_circuit")).toBeInTheDocument();

    await user.selectOptions(
      screen.getByRole("combobox", { name: "Filter by severity" }),
      "warning",
    );
    expect(screen.queryByText("required_asset_tag")).not.toBeInTheDocument();
    expect(screen.getByText("duplicate_circuit")).toBeInTheDocument();

    await user.clear(
      screen.getByRole("searchbox", { name: "Search validation issues" }),
    );
    await user.type(
      screen.getByRole("searchbox", { name: "Search validation issues" }),
      "no match",
    );
    expect(
      screen.getByText("No issues match these filters"),
    ).toBeInTheDocument();
  });

  it("explains when issue details are bounded", () => {
    render(
      <IssueTable
        issueCount={12_500}
        issues={issues}
        issuesTruncated
      />,
    );

    expect(screen.getByText("2 shown")).toBeInTheDocument();
    expect(
      screen.getByText(/bounded set of 12,500 detected issues/i),
    ).toBeInTheDocument();
  });
});
