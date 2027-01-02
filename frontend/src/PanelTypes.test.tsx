import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const FIELD = "Panel types of this register";

const metrics = {
  total_rows: 24,
  valid_rows: 20,
  issue_count: 5,
  returned_issue_count: 5,
  issues_truncated: false,
  error_count: 0,
  warning_count: 4,
  info_count: 1,
};

const ACTION = (type: string) => `Name ${type} as a panel type and validate again`;
const REFUSAL = "What the API says of the panel types.";

// A finding of the rule as the API gives it: the type is its value, and a
// finding about a type that cannot be named has none.
function unnamed(id: number, type: string | null) {
  return {
    id,
    severity: "info",
    rule: "UNNAMED_PANEL_TYPE",
    row: null,
    asset_tag: null,
    field: "asset_type",
    value: type,
    message: `The message of finding ${id}.`,
    suggestion: null,
  };
}

const actions = () =>
  screen.queryAllByRole("button", { name: /^Name .+ as a panel type/ }).map((button) => button.textContent);

function runOf(id: string, panelTypes: string[] | null, issues: unknown[] = []) {
  return {
    id,
    filename: "register.csv",
    created_at: "2026-07-30T09:30:00Z",
    software_version: "0.2.0",
    quality_score: issues.length > 0 ? 61.2 : 100,
    can_be_accepted: true,
    panel_types: panelTypes,
    metrics: issues.length > 0 ? metrics : { ...metrics, issue_count: 0, warning_count: 0, info_count: 0 },
    issues,
    download_urls: { excel: `/x/${id}.xlsx`, pdf: `/x/${id}.pdf` },
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const matched = {
  filename: "register.csv",
  columns: [{ header: "asset_tag", canonical_field: "asset_tag" }],
  unmatched_canonical_fields: [],
};
const unmatched = {
  filename: "register.csv",
  columns: [{ header: "Tag", canonical_field: null }],
  unmatched_canonical_fields: ["asset_tag"],
};

interface Served {
  inspection?: unknown;
  // The answers to POST /validations, in order. The last one repeats.
  runs?: Array<() => Response>;
  listed?: unknown[];
  saved?: unknown[];
  save?: () => Response;
}

function serve({ inspection = matched, runs = [], listed = [], saved = [], save }: Served) {
  const sentRuns: Array<string | null> = [];
  const sentSaves: Array<Record<string, unknown>> = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input).replace(/^.*\/api\/v1/, "");
      const method = init?.method ?? "GET";
      let answer = json([]);
      if (path === "/config") answer = json({ auth_required: false, retention_minutes: 0 });
      else if (path === "/inspections") answer = json(inspection);
      else if (path === "/validations" && method === "POST") {
        const sent = (init?.body as FormData).get("panel_types");
        sentRuns.push(sent as string | null);
        const next = runs[Math.min(sentRuns.length, runs.length) - 1];
        answer = next ? next() : json({ detail: "Stopped here." }, 400);
      } else if (path === "/validations") answer = json(listed);
      else if (path === "/mappings" && method === "POST") {
        const body = JSON.parse(init?.body as string) as Record<string, unknown>;
        sentSaves.push(body);
        answer = save
          ? save()
          : json({ id: "m-new", created_at: "", updated_at: "", panel_types: [], ...body }, 201);
      } else if (path === "/mappings") answer = json(saved);
      return Promise.resolve(answer);
    }),
  );
  return { sentRuns, sentSaves };
}

const recent = () => within(screen.getByRole("region", { name: "Recent runs" }));

async function open() {
  const user = userEvent.setup();
  render(<App />);
  await user.upload(
    screen.getByLabelText("Asset register"),
    new File(["fictional"], "register.csv", { type: "text/csv" }),
  );
  return { user, field: await screen.findByLabelText(FIELD) };
}

describe("Panel types on the page", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("names the four built-in words and sends the types that were entered", async () => {
    const { sentRuns } = serve({});
    const { user, field } = await open();

    expect(field).toHaveAccessibleDescription(
      /panel, switchboard, distribution board or distribution_board/,
    );
    await user.click(screen.getByRole("button", { name: "Run validation" }));
    await user.type(field, " MCC {Enter}{Enter}Board, main{Enter} Dist  Board ");
    await user.click(screen.getByRole("button", { name: "Run validation" }));

    await waitFor(() => expect(sentRuns).toHaveLength(2));
    expect(sentRuns[0]).toBeNull();
    expect(JSON.parse(sentRuns[1] ?? "")).toEqual(["MCC", "Board, main", "Dist  Board"]);

    await user.upload(
      screen.getByLabelText("Asset register"),
      new File(["fictional"], "another.csv", { type: "text/csv" }),
    );
    expect(screen.getByLabelText(FIELD)).toHaveValue("");
  });

  it("offers one action for the type of each finding, which names it and validates again", async () => {
    const { sentRuns } = serve({
      runs: [
        () => json(runOf("run-1", [], [unnamed(7, "MCC"), unnamed(8, "Board, main")])),
        () => json(runOf("run-2", ["Board, main"])),
      ],
    });
    const { user, field } = await open();
    await user.click(screen.getByRole("button", { name: "Run validation" }));

    await screen.findByText("The message of finding 8.");
    expect(actions()).toEqual([ACTION("MCC"), ACTION("Board, main")]);
    expect(field).toHaveValue("");
    expect(sentRuns).toEqual([null]);

    await user.click(screen.getByRole("button", { name: ACTION("Board, main") }));

    expect(
      await screen.findByText(
        "Before Board, main was named: quality score 61.2 out of 100 with 5 issues.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Quality score: 100 out of 100")).toBeInTheDocument();
    expect(screen.getByLabelText(FIELD)).toHaveValue("Board, main");
    expect(sentRuns.map((sent) => sent && (JSON.parse(sent) as unknown))).toEqual([
      null,
      ["Board, main"],
    ]);
  });

  it("offers no action for a run that was opened again or for a finding without a value", async () => {
    serve({
      listed: [runOf("run-1", [])],
      runs: [
        () =>
          json(
            runOf("run-3", ["mcc"], [
              unnamed(7, null),
              unnamed(8, "MCC"),
              unnamed(9, "Owner's DB"),
              { ...unnamed(10, "PNL-1"), rule: "INVALID_PANEL_REFERENCE" },
            ]),
          ),
      ],
    });
    const { user } = await open();
    await user.type(screen.getByLabelText(FIELD), "mcc");
    await user.click(screen.getByRole("button", { name: "Run validation" }));

    const row = (await screen.findByText("The message of finding 7.")).closest("tr") as HTMLElement;
    expect(within(row).getByText("no value")).toBeInTheDocument();
    expect(actions()).toEqual([ACTION("Owner's DB")]);

    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(json(runOf("run-1", [], [unnamed(7, "MCC")])))),
    );
    await user.click(recent().getAllByRole("button", { name: /register\.csv/ })[0] as HTMLElement);
    await screen.findByText("The message of finding 7.");
    expect(actions()).toEqual([]);
  });

  it("saves the panel types with a mapping and fills the field from a saved one", async () => {
    const boards = {
      id: "m-1",
      name: "Boards",
      mapping: { Tag: "asset_tag" },
      panel_types: ["DB", "Board, main"],
      created_at: "2026-07-30T09:30:00Z",
      updated_at: "2026-07-30T09:30:00Z",
    };
    const { sentSaves, sentRuns } = serve({ inspection: unmatched, saved: [boards] });
    const { user, field } = await open();

    await user.type(field, "MCC");
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await user.type(screen.getByLabelText("Save these choices as"), "Site A");
    await user.click(screen.getByRole("button", { name: "Save mapping" }));
    await waitFor(() => expect(sentSaves).toHaveLength(1));
    expect(sentSaves[0]?.panel_types).toEqual(["MCC"]);

    await user.selectOptions(screen.getByLabelText("Tag"), "");
    await user.selectOptions(screen.getByLabelText("Saved mapping"), "Boards");
    await user.click(screen.getByRole("button", { name: "Apply mapping" }));
    expect(field).toHaveValue("DB\nBoard, main");
    expect(screen.getByText(/Panel types: DB; Board, main\.$/)).toBeInTheDocument();

    // A type with a comma goes back as the one type that it is.
    await user.type(screen.getByLabelText("Save these choices as"), "Site B");
    await user.click(screen.getByRole("button", { name: "Save mapping" }));
    await waitFor(() => expect(sentSaves).toHaveLength(2));
    expect(sentSaves[1]?.panel_types).toEqual(["DB", "Board, main"]);
    await user.click(screen.getByRole("button", { name: "Run validation" }));
    await waitFor(() => expect(sentRuns).toHaveLength(1));
    expect(JSON.parse(sentRuns[0] ?? "")).toEqual(["DB", "Board, main"]);
  });

  it("says in the result and in the recent runs which panel types a run had", async () => {
    serve({
      listed: [
        { ...runOf("old-1", null), filename: "before-0007.csv", created_at: "2026-07-01T09:30:00Z" },
        { ...runOf("old-2", []), filename: "plain.csv", created_at: "2026-07-02T09:30:00Z" },
      ],
      runs: [() => json(runOf("run-1", ["MCC", "DB"]))],
    });
    const { user } = await open();

    expect(await recent().findByRole("button", { name: /before-0007\.csv/ })).toHaveTextContent(
      "Panel types named: not recorded",
    );
    expect(recent().getByRole("button", { name: /plain\.csv/ })).toHaveTextContent(
      "Panel types named: none",
    );

    await user.click(screen.getByRole("button", { name: "Run validation" }));
    const results = await screen.findByRole("region", { name: "Analysis results" });
    expect(within(results).getByText("Panel types named: MCC, DB")).toBeInTheDocument();
    expect(recent().getByRole("button", { name: /register\.csv/ })).toHaveTextContent(
      "Panel types named: MCC, DB",
    );
  });

  it("shows at the field what the API refuses of a validation, in its words", async () => {
    serve({ runs: [() => json({ detail: REFUSAL, field: "panel_types" }, 422)] });
    const { user, field } = await open();

    expect(field).not.toBeInvalid();
    await user.type(field, "x".repeat(65));
    await user.click(screen.getByRole("button", { name: "Run validation" }));

    await waitFor(() => expect(field).toBeInvalid());
    expect(field).toHaveAccessibleDescription(new RegExp(REFUSAL));
    expect(field).toHaveFocus();
    expect(screen.queryByText("Analysis could not be completed")).not.toBeInTheDocument();

    await user.type(field, "{Backspace}");
    expect(field).not.toBeInvalid();
    expect(screen.queryByText(REFUSAL)).not.toBeInTheDocument();
  });

  it("shows a refusal that names no field with the other errors", async () => {
    serve({
      runs: [
        () => json({ detail: REFUSAL }, 422),
        () => json({ detail: REFUSAL, field: "panel_types" }, 400),
      ],
    });
    const { user, field } = await open();

    for (const attempt of [1, 2]) {
      await user.type(field, "x");
      await user.click(screen.getByRole("button", { name: "Run validation" }));
      expect(await screen.findByText("Analysis could not be completed")).toBeInTheDocument();
      expect(screen.getByText(REFUSAL)).toBeInTheDocument();
      expect(field, `attempt ${attempt}`).not.toBeInvalid();
    }
  });

  it("shows at the field what the API refuses of a saved mapping, in its words", async () => {
    const { sentSaves } = serve({
      inspection: unmatched,
      save: () => json({ detail: REFUSAL, field: "panel_types" }, 422),
    });
    const { user, field } = await open();

    await user.type(field, "a{Enter}b");
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await user.type(screen.getByLabelText("Save these choices as"), "Site A");
    await user.click(screen.getByRole("button", { name: "Save mapping" }));

    await waitFor(() => expect(field).toBeInvalid());
    expect(field).toHaveAccessibleDescription(new RegExp(REFUSAL));
    expect(screen.getByText("Not saved. See the field for panel types.")).toBeInTheDocument();
    expect(sentSaves[0]?.panel_types).toEqual(["a", "b"]);
    expect(field).toHaveFocus();

    // The same refusal again moves the focus again.
    await user.click(screen.getByRole("button", { name: "Save mapping" }));
    await waitFor(() => expect(sentSaves).toHaveLength(2));
    await waitFor(() => expect(field).toHaveFocus());
  });

  it("is reached, filled and used with the keyboard alone", async () => {
    const { sentRuns } = serve({
      runs: [
        () => json(runOf("run-1", ["MCC"], [unnamed(7, "DB")])),
        () => json(runOf("run-2", ["MCC", "DB"])),
      ],
    });
    const { user, field } = await open();

    expect(screen.getByRole("textbox", { name: FIELD })).toBe(field);
    screen.getByLabelText("Asset register").focus();
    for (let presses = 0; presses < 10 && document.activeElement !== field; presses += 1) {
      await user.tab();
    }
    expect(field).toHaveFocus();
    await user.keyboard("MCC");
    const run = screen.getByRole("button", { name: "Run validation" });
    for (let presses = 0; presses < 10 && document.activeElement !== run; presses += 1) {
      await user.tab();
    }
    expect(run).toHaveFocus();
    await user.keyboard("{Enter}");

    const action = await screen.findByRole("button", { name: ACTION("DB") });
    action.focus();
    await user.keyboard("{Enter}");

    await waitFor(() => expect(sentRuns).toHaveLength(2));
    expect(sentRuns.map((sent) => JSON.parse(sent ?? "") as unknown)).toEqual([
      ["MCC"],
      ["MCC", "DB"],
    ]);
    expect(await screen.findByLabelText(FIELD)).toHaveValue("MCC\nDB");
  });
});
