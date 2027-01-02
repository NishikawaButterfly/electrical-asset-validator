import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type {
  ComparisonResult,
  InspectionResult,
} from "./types/api";

const validationResult = {
  id: "validation-1",
  filename: "asset-register.csv",
  created_at: "2026-07-30T09:30:00Z",
  software_version: "0.1.9",
  quality_score: 82.5,
  can_be_accepted: false,
  metrics: {
    total_rows: 24,
    valid_rows: 22,
    issue_count: 2,
    returned_issue_count: 2,
    issues_truncated: false,
    error_count: 1,
    warning_count: 1,
    info_count: 0,
  },
  issues: [
    {
      id: 101,
      severity: "error",
      rule: "required_asset_tag",
      row: 8,
      asset_tag: null,
      field: "asset_tag",
      value: null,
      message: "Asset tag is missing.",
      suggestion: "Provide a unique asset tag.",
    },
    {
      id: 102,
      severity: "warning",
      rule: "duplicate_circuit",
      row: 14,
      asset_tag: "PDU-A-01",
      field: "circuit",
      value: "C-07",
      message: "Circuit name is duplicated.",
      suggestion: "Confirm the circuit assignment.",
    },
  ],
  download_urls: {
    excel: "/api/v1/validations/validation-1/report.xlsx",
    pdf: "/api/v1/validations/validation-1/report.pdf",
  },
};

const comparisonResult: ComparisonResult = {
  id: "comparison-1",
  before_filename: "revision-a.csv",
  after_filename: "revision-b.xlsx",
  created_at: "2026-07-30T10:00:00Z",
  software_version: "0.2.0",
  summary: {
    added: 1,
    removed: 1,
    changed: 1,
    unchanged: 20,
  },
  added: [{ asset_tag: "UPS-B-02", row: 25 }],
  removed: [{ asset_tag: "UPS-B-01", row: 21 }],
  changed: [
    {
      asset_tag: "PDU-A-01",
      changes: [{ field: "panel", before: "LV-01", after: "LV-02" }],
    },
  ],
  download_urls: {
    excel: "/api/v1/comparisons/comparison-1/report.xlsx",
    pdf: "/api/v1/comparisons/comparison-1/report.pdf",
  },
};

const matchedInspection: InspectionResult = {
  filename: "asset-register.csv",
  columns: [
    { header: "asset_tag", canonical_field: "asset_tag" },
    { header: "circuit_ref", canonical_field: "circuit_ref" },
  ],
  unmatched_canonical_fields: [],
};

const unmatchedInspection: InspectionResult = {
  filename: "asset-register.csv",
  columns: [
    { header: "asset_tag", canonical_field: "asset_tag" },
    { header: "Voltage (V)", canonical_field: null },
    { header: "Power Rating", canonical_field: null },
  ],
  unmatched_canonical_fields: ["voltage_v", "power_kw"],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("App", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(jsonResponse([]))),
    );
  });

  it("starts with honest empty history and no fabricated result", async () => {
    render(<App />);

    expect(
      screen.getByRole("heading", {
        name: "Trust the register before it reaches site.",
      }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Quality score")).not.toBeInTheDocument();
    expect(await screen.findByText("No runs yet")).toBeInTheDocument();
  });

  it("shows the demo notice only when the build sets one", async () => {
    vi.stubEnv("VITE_DEMO_NOTICE", "Public demo. Fictional data only.");
    const first = render(<App />);
    expect(
      await screen.findByText("Public demo. Fictional data only."),
    ).toBeInTheDocument();
    first.unmount();
    vi.unstubAllEnvs();

    render(<App />);
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("uploads a file with the expected multipart field and renders results", async () => {
    const resultWithBoundaryScore = {
      ...validationResult,
      quality_score: 99.9,
    };
    const fetchMock = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).endsWith("/api/v1/inspections") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(matchedInspection));
        }
        if (String(input).endsWith("/api/v1/validations") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(resultWithBoundaryScore));
        }
        return Promise.resolve(jsonResponse([]));
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);

    const file = new File(["asset_tag,circuit\nPDU-A-01,C-01"], "asset-register.csv", {
      type: "text/csv",
    });
    await user.upload(screen.getByLabelText("Asset register"), file);
    await user.click(screen.getByRole("button", { name: "Run validation" }));

    expect(await screen.findByText("Validation complete")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "asset-register.csv" }),
    ).toBeInTheDocument();
    expect(screen.getByText("required_asset_tag")).toBeInTheDocument();
    expect(
      screen.getByLabelText("Quality score: 99.9 out of 100"),
    ).toBeInTheDocument();
    expect(
      screen.queryByLabelText("Quality score: 100 out of 100"),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download Excel" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeEnabled();

    const postCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith("/api/v1/validations") && init?.method === "POST",
    );
    expect(postCall).toBeDefined();
    const body = postCall?.[1]?.body as FormData;
    expect(body.get("file")).toBe(file);
    expect(body.get("mapping")).toBeNull();
  });

  it("inspects the selected file and offers mapping for unmatched columns", async () => {
    const fetchMock = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).endsWith("/api/v1/inspections") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(unmatchedInspection));
        }
        return Promise.resolve(jsonResponse([]));
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);

    const file = new File(["Voltage (V)\n230"], "asset-register.csv", {
      type: "text/csv",
    });
    await user.upload(screen.getByLabelText("Asset register"), file);

    expect(
      await screen.findByText("Map unrecognized columns"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Still missing: voltage_v, power_kw."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Voltage (V)")).toBeInTheDocument();
    expect(screen.getByLabelText("Power Rating")).toBeInTheDocument();
    expect(screen.queryByLabelText("asset_tag")).not.toBeInTheDocument();

    const inspectionCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith("/api/v1/inspections") && init?.method === "POST",
    );
    expect(inspectionCall).toBeDefined();
    const body = inspectionCall?.[1]?.body as FormData;
    expect(body.get("file")).toBe(file);
  });

  it("shows no mapping panel when every canonical field is matched", async () => {
    const fetchMock = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).endsWith("/api/v1/inspections") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(matchedInspection));
        }
        return Promise.resolve(jsonResponse([]));
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);

    const file = new File(["asset_tag\nPDU-A-01"], "asset-register.csv", {
      type: "text/csv",
    });
    await user.upload(screen.getByLabelText("Asset register"), file);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          String(input).endsWith("/api/v1/inspections"),
        ),
      ).toBe(true);
    });
    expect(
      screen.queryByText("Map unrecognized columns"),
    ).not.toBeInTheDocument();
  });

  it("sends the selected mapping with the validation upload", async () => {
    const fetchMock = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).endsWith("/api/v1/inspections") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(unmatchedInspection));
        }
        if (String(input).endsWith("/api/v1/validations") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(validationResult));
        }
        return Promise.resolve(jsonResponse([]));
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);

    const file = new File(["Voltage (V)\n230"], "asset-register.csv", {
      type: "text/csv",
    });
    await user.upload(screen.getByLabelText("Asset register"), file);

    await user.selectOptions(
      await screen.findByLabelText("Voltage (V)"),
      "voltage_v",
    );
    expect(screen.getByText("Still missing: power_kw.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Run validation" }));

    expect(await screen.findByText("Validation complete")).toBeInTheDocument();
    const postCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith("/api/v1/validations") && init?.method === "POST",
    );
    expect(postCall).toBeDefined();
    const body = postCall?.[1]?.body as FormData;
    expect(body.get("file")).toBe(file);
    expect(body.get("mapping")).toBe(
      JSON.stringify({ "Voltage (V)": "voltage_v" }),
    );
  });

  it("falls back to a plain submission when inspection fails", async () => {
    const fetchMock = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).endsWith("/api/v1/inspections") && init?.method === "POST") {
          return Promise.resolve(
            jsonResponse({ detail: "Inspection unavailable." }, 500),
          );
        }
        if (String(input).endsWith("/api/v1/validations") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(validationResult));
        }
        return Promise.resolve(jsonResponse([]));
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);

    const file = new File(["Voltage (V)\n230"], "asset-register.csv", {
      type: "text/csv",
    });
    await user.upload(screen.getByLabelText("Asset register"), file);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([input]) =>
          String(input).endsWith("/api/v1/inspections"),
        ),
      ).toBe(true);
    });
    expect(
      screen.queryByText("Map unrecognized columns"),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Run validation" }));

    expect(await screen.findByText("Validation complete")).toBeInTheDocument();
    const postCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith("/api/v1/validations") && init?.method === "POST",
    );
    expect(postCall).toBeDefined();
    const body = postCall?.[1]?.body as FormData;
    expect(body.get("file")).toBe(file);
    expect(body.get("mapping")).toBeNull();
  });

  it("hides the token prompt on open deployments", async () => {
    render(<App />);

    expect(await screen.findByText("No runs yet")).toBeInTheDocument();
    expect(screen.queryByLabelText("API token")).not.toBeInTheDocument();
  });

  it("asks for a token when the backend requires auth and sends it as a bearer header", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith("/api/v1/config") && init?.method !== "POST") {
        return Promise.resolve(jsonResponse({ auth_required: true }));
      }
      return Promise.resolve(jsonResponse([]));
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);

    const tokenInput = await screen.findByLabelText("API token");
    // Until a token is supplied, no history request goes out to fail.
    expect(
      fetchMock.mock.calls.some(([input]) =>
        String(input).endsWith("/api/v1/validations"),
      ),
    ).toBe(false);

    await user.type(tokenInput, "alpha-team-shared-token");
    await user.click(screen.getByRole("button", { name: "Use token" }));

    await waitFor(() => {
      const listCall = fetchMock.mock.calls.find(([input]) =>
        String(input).endsWith("/api/v1/validations"),
      );
      expect(listCall).toBeDefined();
      expect(new Headers(listCall?.[1]?.headers).get("Authorization")).toBe(
        "Bearer alpha-team-shared-token",
      );
    });
  });

  it("compares CSV and XLSX revisions with the expected multipart fields", async () => {
    const fetchMock = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit) => {
        if (String(input).endsWith("/api/v1/inspections") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(matchedInspection));
        }
        if (String(input).endsWith("/api/v1/comparisons") && init?.method === "POST") {
          return Promise.resolve(jsonResponse(comparisonResult));
        }
        return Promise.resolve(jsonResponse([]));
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("tab", { name: /Compare revisions/ }));
    const before = new File(["asset_tag\nUPS-B-01"], "revision-a.csv", {
      type: "text/csv",
    });
    const after = new File(["workbook"], "revision-b.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    await user.upload(screen.getByLabelText("Before revision"), before);
    await user.upload(screen.getByLabelText("After revision"), after);
    await user.click(screen.getByRole("button", { name: "Compare revisions" }));

    expect(
      await screen.findByRole("heading", { name: "Revision summary" }),
    ).toBeInTheDocument();
    expect(screen.getByText("PDU-A-01")).toBeInTheDocument();
    expect(screen.getByText("LV-01")).toBeInTheDocument();
    expect(screen.getByText("LV-02")).toBeInTheDocument();

    await waitFor(() => {
      const postCall = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input).endsWith("/api/v1/comparisons") &&
          init?.method === "POST",
      );
      const body = postCall?.[1]?.body as FormData;
      expect(body.get("before_file")).toBe(before);
      expect(body.get("after_file")).toBe(after);
    });
  });
});

type RevisionColumns = Record<string, string | null>;

const canonicalFields = [
  "asset_tag",
  "asset_name",
  "asset_type",
  "location",
  "panel_tag",
  "circuit_ref",
  "voltage_v",
  "power_kw",
  "status",
];

// What the API answers for a file that has every canonical header except the
// ones in "missing", and the extra headers in "unmatched".
function inspectionOf(missing: string[], unmatched: string[]): InspectionResult {
  const columns: RevisionColumns = {};
  for (const header of unmatched) columns[header] = null;
  for (const field of canonicalFields) {
    if (!missing.includes(field)) columns[field] = field;
  }
  return {
    filename: "revision.csv",
    columns: Object.entries(columns).map(([header, canonical_field]) => ({
      header,
      canonical_field,
    })),
    unmatched_canonical_fields: missing,
  };
}

function csvFile(name: string): File {
  return new File(["fictional"], name, { type: "text/csv" });
}

// Answers each inspection by the name of the file. A file without an
// inspection gets a refusal, as an unreadable file would.
function stubComparisonApi(
  inspections: Record<string, InspectionResult>,
  compare: () => Response = () => jsonResponse(comparisonResult),
) {
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      const body = init.body as FormData;
      if (String(input).endsWith("/api/v1/inspections")) {
        const inspection = inspections[(body.get("file") as File).name];
        return Promise.resolve(
          inspection
            ? jsonResponse(inspection)
            : jsonResponse({ detail: "Unreadable." }, 400),
        );
      }
      if (String(input).endsWith("/api/v1/comparisons")) {
        return Promise.resolve(compare());
      }
      return Promise.resolve(jsonResponse(validationResult));
    }
    return Promise.resolve(jsonResponse([]));
  });
  vi.stubGlobal("fetch", fetchMock);

  return {
    posted(path: string): FormData[] {
      return fetchMock.mock.calls
        .filter(
          ([input, init]) =>
            String(input).endsWith(`/api/v1/${path}`) && init?.method === "POST",
        )
        .map(([, init]) => init?.body as FormData);
    },
  };
}

function sentMapping(body: FormData | undefined, field: string): unknown {
  const value = body?.get(field);
  return typeof value === "string" ? JSON.parse(value) : null;
}

describe("Recent runs", () => {
  // The answers by path, without the part that all have in common.
  function serve(answers: Record<string, () => Response>) {
    const requests: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input).replace(/^.*\/api\/v1\//, "");
        requests.push(`${init?.method ?? "GET"} ${path}`);
        return Promise.resolve(
          (answers[path] ?? (() => jsonResponse([])))(),
        );
      }),
    );
    return requests;
  }

  const older = { ...validationResult, id: "validation-0", filename: "older.csv", created_at: "2026-07-29T09:30:00Z" };
  const lists = {
    validations: () => jsonResponse([validationResult, older]),
    comparisons: () => jsonResponse([comparisonResult]),
  };

  beforeEach(() => {
    window.localStorage.clear();
  });

  it("lists validations and comparisons together, the newest first", async () => {
    serve(lists);
    render(<App />);

    const comparison = await screen.findByRole("button", {
      name: /revision-a\.csv → revision-b\.xlsx/,
    });
    expect(comparison).toHaveTextContent("Comparison3 assets differ");
    const names = screen
      .getAllByRole("button")
      .map((button) => button.querySelector("strong")?.title)
      .filter(Boolean);
    expect(names).toEqual([
      "revision-a.csv → revision-b.xlsx",
      "asset-register.csv",
      "older.csv",
    ]);
  });

  // What the list shows of a run after its file: the decision, the score and the findings.
  const outcome = (name: RegExp) =>
    within(screen.getByRole("region", { name: "Recent runs" }))
      .getByRole("button", { name })
      .querySelector(".recent-item__meta");
  const counted = (errors: number, warnings: number) => ({
    ...validationResult.metrics,
    issue_count: errors + warnings,
    error_count: errors,
    warning_count: warnings,
  });

  it("states for each run whether its register can be accepted, before the score", async () => {
    const warned = {
      ...older,
      id: "validation-2",
      filename: "warned.csv",
      quality_score: 70,
      can_be_accepted: true,
      metrics: counted(0, 3),
    };
    const clean = {
      ...older,
      id: "validation-3",
      filename: "clean.csv",
      quality_score: 100,
      can_be_accepted: true,
      metrics: counted(0, 0),
    };
    serve({ validations: () => jsonResponse([validationResult, warned, clean]) });
    render(<App />);
    await screen.findByRole("button", { name: /clean\.csv/ });

    const shown = [/asset-register\.csv/, /warned\.csv/, /clean\.csv/].map(outcome);
    expect(shown.map((meta) => meta?.textContent)).toEqual([
      "Cannot be accepted82.52 issues",
      "Can be accepted703 issues",
      "Can be accepted1000 issues",
    ]);
    const pills = shown.map((meta) => meta?.querySelector(".decision-pill"));
    expect(pills.map((pill) => pill?.getAttribute("class"))).toEqual([
      "decision-pill decision-pill--error",
      "decision-pill decision-pill--warning",
      "decision-pill decision-pill--success",
    ]);
    // Without colour the icons tell them apart, and the score has one look.
    expect(new Set(pills.map((pill) => pill?.querySelector("svg")?.innerHTML)).size).toBe(3);
    expect(
      shown.map((meta) => meta?.querySelector(".quality-pill")?.getAttribute("class")),
    ).toEqual(["quality-pill", "quality-pill", "quality-pill"]);
  });

  it("announces the decision of a reopened run before its score", async () => {
    serve({
      ...lists,
      "validations/validation-1": () => jsonResponse(validationResult),
    });
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /asset-register\.csv/ }));

    expect(
      await screen.findByText(
        "Opened validation for asset-register.csv. Cannot be accepted. " +
          "Quality score 82.5 out of 100 with 2 issues.",
      ),
    ).toHaveAttribute("aria-live", "polite");
  });

  it.each([
    ["Can be accepted", 0, 1],
    ["Cannot be accepted", 1, 0],
  ])("announces the decision of a run just made and puts it in the list: %s", async (decision, errors, warnings) => {
    const made = {
      ...validationResult,
      quality_score: 97.5,
      can_be_accepted: errors === 0,
      metrics: counted(errors, warnings),
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
        Promise.resolve(
          jsonResponse(
            init?.method !== "POST"
              ? []
              : String(input).endsWith("/validations")
                ? made
                : matchedInspection,
          ),
        ),
      ),
    );
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByText("No runs yet")).toBeInTheDocument();

    await user.upload(screen.getByLabelText("Asset register"), csvFile("asset-register.csv"));
    await user.click(screen.getByRole("button", { name: "Run validation" }));

    expect(
      await screen.findByText(
        `Validation complete for asset-register.csv. ${decision}. ` +
          "Quality score 97.5 out of 100 with 1 issue.",
      ),
    ).toHaveAttribute("aria-live", "polite");
    expect(outcome(/asset-register\.csv/)?.textContent).toBe(`${decision}97.51 issue`);
  });

  it("reopens a comparison and downloads both of its reports", async () => {
    const requests = serve({
      ...lists,
      "comparisons/comparison-1": () => jsonResponse(comparisonResult),
      "comparisons/comparison-1/report.xlsx": () => new Response("workbook"),
      "comparisons/comparison-1/report.pdf": () => new Response("pdf"),
    });
    vi.stubGlobal(
      "URL",
      Object.assign(URL, {
        createObjectURL: () => "blob:report",
        revokeObjectURL: () => undefined,
      }),
    );
    const saved: string[] = [];
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        saved.push(this.download);
      });
    const user = userEvent.setup();
    render(<App />);

    await user.click(
      await screen.findByRole("button", { name: /revision-a\.csv → / }),
    );
    expect(
      await screen.findByRole("heading", { name: "Revision summary" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Run at 2026-07-30 10:00 UTC, software version 0.2.0"),
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Compare revisions/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await user.click(screen.getByRole("button", { name: "Download Excel" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    await user.click(screen.getByRole("button", { name: "Download PDF" }));
    await waitFor(() => expect(saved).toHaveLength(2));

    expect(saved).toEqual([
      "revision-b-comparison-report.xlsx",
      "revision-b-comparison-report.pdf",
    ]);
    expect(requests.slice(-3)).toEqual([
      "GET comparisons/comparison-1",
      "GET comparisons/comparison-1/report.xlsx",
      "GET comparisons/comparison-1/report.pdf",
    ]);
    click.mockRestore();
  });

  it("says why a report of a comparison could not be downloaded", async () => {
    serve({
      ...lists,
      "comparisons/comparison-1": () => jsonResponse(comparisonResult),
      "comparisons/comparison-1/report.pdf": () =>
        jsonResponse({ detail: "Comparison not found." }, 404),
    });
    const user = userEvent.setup();
    render(<App />);

    await user.click(
      await screen.findByRole("button", { name: /revision-a\.csv → / }),
    );
    await user.click(await screen.findByRole("button", { name: "Download PDF" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Comparison not found.",
    );
  });

  it("puts a comparison in the list as soon as it is made", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
        Promise.resolve(
          jsonResponse(
            init?.method !== "POST"
              ? []
              : String(input).endsWith("/comparisons")
                ? {
                    ...comparisonResult,
                    summary: { added: 0, removed: 0, changed: 0, unchanged: 3 },
                  }
                : matchedInspection,
          ),
        ),
      ),
    );
    const user = userEvent.setup();
    render(<App />);
    expect(await screen.findByText("No runs yet")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /Compare revisions/ }));
    const file = (name: string) => new File(["asset_tag"], name, { type: "text/csv" });
    await user.upload(screen.getByLabelText("Before revision"), file("a.csv"));
    await user.upload(screen.getByLabelText("After revision"), file("b.csv"));
    await user.click(screen.getByRole("button", { name: "Compare revisions" }));

    expect(
      await screen.findByRole("button", { name: /revision-a\.csv → / }),
    ).toHaveTextContent("ComparisonNo differences");
  });

  it("shows a difference that cannot be seen", async () => {
    const changes = [
      { field: "location", before: "Room\u00a01", after: "Room 1" },
      { field: "panel_tag", before: null, after: "PNL-1" },
    ];
    serve({
      ...lists,
      "comparisons/comparison-1": () =>
        jsonResponse({
          ...comparisonResult,
          changed: [{ asset_tag: "PDU-A-01", changes }],
        }),
    });
    const user = userEvent.setup();
    render(<App />);

    await user.click(
      await screen.findByRole("button", { name: /revision-a\.csv → / }),
    );

    expect(await screen.findByText("Room\\xa01")).toBeInTheDocument();
    expect(screen.getByText("Room 1")).toBeInTheDocument();
    expect(screen.getByText("Empty")).toBeInTheDocument();
  });

  it("does not show half a history when one of its lists fails", async () => {
    serve({
      ...lists,
      comparisons: () => jsonResponse({ detail: "The database is busy." }, 500),
    });
    render(<App />);

    expect(await screen.findByText("History is unavailable")).toBeInTheDocument();
    expect(screen.getByText("The database is busy.")).toBeInTheDocument();
    expect(screen.queryByText("asset-register.csv")).not.toBeInTheDocument();
  });
});

describe("Column mapping in the Compare tab", () => {
  const tagAndPower = inspectionOf(
    ["asset_tag", "power_kw"],
    ["Tag", "Power (kW)"],
  );

  async function openCompareTab() {
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("tab", { name: /Compare revisions/ }));
    return {
      user,
      before: (name: string) =>
        user.upload(screen.getByLabelText("Before revision"), csvFile(name)),
      after: (name: string) =>
        user.upload(screen.getByLabelText("After revision"), csvFile(name)),
      compare: () =>
        user.click(screen.getByRole("button", { name: "Compare revisions" })),
    };
  }

  beforeEach(() => {
    window.localStorage.clear();
  });

  it("maps a header that both files have once and applies it to both", async () => {
    const server = stubComparisonApi({
      "may.csv": tagAndPower,
      "june.csv": tagAndPower,
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");

    expect(
      await screen.findByText("Still missing: asset_tag, power_kw."),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Map unrecognized columns")).toHaveLength(1);
    expect(screen.getAllByRole("combobox")).toHaveLength(2);

    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    expect(screen.getByText("Still missing: power_kw.")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Power (kW)"), "power_kw");
    expect(
      screen.getByText("Every canonical field is covered."),
    ).toBeInTheDocument();
    await compare();

    expect(
      await screen.findByRole("heading", { name: "Revision summary" }),
    ).toBeInTheDocument();
    const [body] = server.posted("comparisons");
    const mapping = { Tag: "asset_tag", "Power (kW)": "power_kw" };
    expect(sentMapping(body, "before_mapping")).toEqual(mapping);
    expect(sentMapping(body, "after_mapping")).toEqual(mapping);
  });

  it("maps a header that only one file has for that file", async () => {
    const server = stubComparisonApi({
      "may.csv": inspectionOf(["asset_tag"], ["Tag"]),
      "june.csv": inspectionOf(["asset_tag"], ["Equipment ID"]),
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");

    await user.selectOptions(
      await screen.findByLabelText("Tag (before file)"),
      "asset_tag",
    );
    expect(
      await screen.findByText("Still missing in the after file: asset_tag."),
    ).toBeInTheDocument();
    await user.selectOptions(
      screen.getByLabelText("Equipment ID (after file)"),
      "asset_tag",
    );
    expect(
      screen.getByText("Every canonical field is covered."),
    ).toBeInTheDocument();
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect(sentMapping(body, "before_mapping")).toEqual({ Tag: "asset_tag" });
    expect(sentMapping(body, "after_mapping")).toEqual({
      "Equipment ID": "asset_tag",
    });
  });

  it("applies a choice only to the file that lacks the field", async () => {
    // The after file has asset_tag, and a column headed Tag next to it.
    const server = stubComparisonApi({
      "may.csv": inspectionOf(["asset_tag"], ["Tag"]),
      "june.csv": inspectionOf([], ["Tag"]),
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");

    await user.selectOptions(
      await screen.findByLabelText("Tag (before file)"),
      "asset_tag",
    );
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect(sentMapping(body, "before_mapping")).toEqual({ Tag: "asset_tag" });
    expect(body?.get("after_mapping")).toBeNull();
  });

  it("offers for a shared header the fields that either file lacks", async () => {
    const server = stubComparisonApi({
      "may.csv": inspectionOf(["asset_tag"], ["Tag", "Rating"]),
      "june.csv": inspectionOf(["power_kw"], ["Tag", "Rating"]),
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");

    await user.selectOptions(await screen.findByLabelText("Tag"), "asset_tag");
    await user.selectOptions(screen.getByLabelText("Rating"), "power_kw");
    expect(
      screen.getByText("Every canonical field is covered."),
    ).toBeInTheDocument();
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect(sentMapping(body, "before_mapping")).toEqual({ Tag: "asset_tag" });
    expect(sentMapping(body, "after_mapping")).toEqual({ Rating: "power_kw" });
  });

  it("treats two spellings that the API reads alike as one header", async () => {
    const server = stubComparisonApi({
      "may.csv": inspectionOf(["asset_tag"], ["Equipment ID"]),
      "june.csv": inspectionOf(["asset_tag"], [" equipment-id "]),
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");

    await user.selectOptions(
      await screen.findByLabelText("Equipment ID"),
      "asset_tag",
    );
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect(sentMapping(body, "before_mapping")).toEqual({
      "Equipment ID": "asset_tag",
    });
    expect(sentMapping(body, "after_mapping")).toEqual({
      " equipment-id ": "asset_tag",
    });
  });

  it("carries a choice made for the first file to the second and shows it", async () => {
    const server = stubComparisonApi({
      "may.csv": tagAndPower,
      "june.csv": tagAndPower,
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");

    await user.selectOptions(
      await screen.findByLabelText("Tag (before file)"),
      "asset_tag",
    );
    expect(
      screen.getByText("Still missing in the before file: power_kw."),
    ).toBeInTheDocument();
    await after("june.csv");

    expect(await screen.findByLabelText("Tag")).toHaveValue("asset_tag");
    expect(screen.getByText("Still missing: power_kw.")).toBeInTheDocument();
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect(sentMapping(body, "after_mapping")).toEqual({ Tag: "asset_tag" });
  });

  it("offers no panel and sends no mapping when both files match", async () => {
    const server = stubComparisonApi({
      "may.csv": inspectionOf([], ["Notes"]),
      "june.csv": inspectionOf([], []),
    });
    const { before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");
    await waitFor(() => expect(server.posted("inspections")).toHaveLength(2));
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    expect(
      screen.queryByText("Map unrecognized columns"),
    ).not.toBeInTheDocument();
    const [body] = server.posted("comparisons");
    expect(body?.get("before_mapping")).toBeNull();
    expect(body?.get("after_mapping")).toBeNull();
  });

  it("forgets the choices when both files are replaced", async () => {
    const server = stubComparisonApi({
      "may.csv": tagAndPower,
      "june.csv": tagAndPower,
      "other-a.csv": tagAndPower,
      "other-b.csv": tagAndPower,
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");
    await user.selectOptions(await screen.findByLabelText("Tag"), "asset_tag");

    await user.click(screen.getByRole("button", { name: "Remove may.csv" }));
    expect(screen.getByLabelText("Tag (after file)")).toHaveValue("asset_tag");
    await user.click(screen.getByRole("button", { name: "Remove june.csv" }));
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();

    await before("other-a.csv");
    await after("other-b.csv");
    expect(await screen.findByLabelText("Tag")).toHaveValue("");
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect(body?.get("before_mapping")).toBeNull();
    expect(body?.get("after_mapping")).toBeNull();
  });

  it("drops a choice that only the replaced file could use", async () => {
    const server = stubComparisonApi({
      "may.csv": inspectionOf(["asset_tag"], ["Tag"]),
      "june.csv": inspectionOf(["power_kw"], ["Tag", "Rating"]),
      "april.csv": inspectionOf(["asset_tag"], ["Tag"]),
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");
    await user.selectOptions(
      await screen.findByLabelText("Rating (after file)"),
      "power_kw",
    );
    // Both files have the header, and the before file alone lacks the field.
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");

    await before("april.csv");

    expect(await screen.findByLabelText("Tag")).toHaveValue("");
    expect(screen.getByLabelText("Rating (after file)")).toHaveValue("power_kw");
    await compare();
    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect(body?.get("before_mapping")).toBeNull();
    expect(sentMapping(body, "after_mapping")).toEqual({ Rating: "power_kw" });
  });

  it("follows the files when they are swapped", async () => {
    const server = stubComparisonApi({
      "may.csv": inspectionOf(["asset_tag"], ["Tag"]),
      "june.csv": inspectionOf(["asset_tag"], ["Equipment ID"]),
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");
    await user.selectOptions(
      await screen.findByLabelText("Tag (before file)"),
      "asset_tag",
    );
    await user.selectOptions(
      await screen.findByLabelText("Equipment ID (after file)"),
      "asset_tag",
    );

    await before("june.csv");
    await after("may.csv");

    // June kept its choice while it was in both places. May lost its own.
    expect(
      await screen.findByLabelText("Equipment ID (before file)"),
    ).toHaveValue("asset_tag");
    expect(await screen.findByLabelText("Tag (after file)")).toHaveValue("");
    expect(
      screen.getByText("Still missing in the after file: asset_tag."),
    ).toBeInTheDocument();
    await user.selectOptions(
      screen.getByLabelText("Tag (after file)"),
      "asset_tag",
    );
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect((body?.get("before_file") as File).name).toBe("june.csv");
    expect(sentMapping(body, "before_mapping")).toEqual({
      "Equipment ID": "asset_tag",
    });
    expect(sentMapping(body, "after_mapping")).toEqual({ Tag: "asset_tag" });
  });

  it("keeps the files and the choices after an error", async () => {
    const refusal =
      "After file: Multiple source headers map to the same canonical field: asset_tag.";
    const answers = [
      jsonResponse({ detail: refusal }, 422),
      jsonResponse(comparisonResult),
    ];
    const server = stubComparisonApi(
      { "may.csv": tagAndPower, "june.csv": tagAndPower },
      () => answers.shift() as Response,
    );
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");
    await user.selectOptions(await screen.findByLabelText("Tag"), "asset_tag");
    await compare();

    expect(await screen.findByRole("alert")).toHaveTextContent(refusal);
    expect(screen.getByLabelText("Tag")).toHaveValue("asset_tag");
    expect(screen.getByLabelText("Tag")).toBeEnabled();
    await user.selectOptions(screen.getByLabelText("Power (kW)"), "power_kw");
    await compare();

    expect(
      await screen.findByRole("heading", { name: "Revision summary" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(sentMapping(server.posted("comparisons")[1], "after_mapping")).toEqual(
      { Tag: "asset_tag", "Power (kW)": "power_kw" },
    );
  });

  it("keeps the mappings of the two tabs apart", async () => {
    const server = stubComparisonApi({
      "may.csv": tagAndPower,
      "june.csv": tagAndPower,
      "register.csv": tagAndPower,
    });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");
    await user.selectOptions(await screen.findByLabelText("Tag"), "asset_tag");

    await user.click(screen.getByRole("tab", { name: /Validate file/ }));
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    await user.upload(
      screen.getByLabelText("Asset register"),
      csvFile("register.csv"),
    );
    expect(await screen.findByLabelText("Tag")).toHaveValue("");
    await user.selectOptions(screen.getByLabelText("Power (kW)"), "power_kw");

    await user.click(screen.getByRole("tab", { name: /Compare revisions/ }));
    expect(screen.getByText("may.csv")).toBeInTheDocument();
    expect(screen.getByLabelText("Tag")).toHaveValue("asset_tag");
    expect(screen.getByLabelText("Power (kW)")).toHaveValue("");
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    expect(sentMapping(server.posted("comparisons")[0], "before_mapping")).toEqual(
      { Tag: "asset_tag" },
    );
  });

  it("sends no mapping for a file that could not be inspected", async () => {
    const server = stubComparisonApi({ "may.csv": tagAndPower });
    const { user, before, after, compare } = await openCompareTab();
    await before("may.csv");
    await user.selectOptions(
      await screen.findByLabelText("Tag (before file)"),
      "asset_tag",
    );
    await user.selectOptions(
      screen.getByLabelText("Power (kW) (before file)"),
      "power_kw",
    );
    await after("unreadable.csv");
    await waitFor(() => expect(server.posted("inspections")).toHaveLength(2));

    expect(
      screen.getByText("Every canonical field is covered in the before file."),
    ).toBeInTheDocument();
    await compare();

    await waitFor(() => expect(server.posted("comparisons")).toHaveLength(1));
    const [body] = server.posted("comparisons");
    expect(sentMapping(body, "before_mapping")).toEqual({
      Tag: "asset_tag",
      "Power (kW)": "power_kw",
    });
    expect(body?.get("after_mapping")).toBeNull();
  });

  it("ignores the late answer about a file that was replaced", async () => {
    const late: Array<(response: Response) => void> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) =>
        String(input).endsWith("/api/v1/inspections")
          ? new Promise<Response>((resolve) => late.push(resolve))
          : Promise.resolve(jsonResponse([])),
      ),
    );
    const { before } = await openCompareTab();
    await before("may.csv");
    await before("june.csv");
    expect(late).toHaveLength(2);

    late[1]?.(jsonResponse(inspectionOf(["asset_tag"], ["Equipment ID"])));
    expect(
      await screen.findByLabelText("Equipment ID (before file)"),
    ).toBeInTheDocument();
    late[0]?.(jsonResponse(inspectionOf(["asset_tag"], ["Tag"])));
    await new Promise((resolve) => window.setTimeout(resolve, 20));

    expect(screen.queryByLabelText("Tag (before file)")).not.toBeInTheDocument();
    expect(
      screen.getByLabelText("Equipment ID (before file)"),
    ).toBeInTheDocument();
  });

  it("reaches each dropdown and then the button with the keyboard", async () => {
    stubComparisonApi({ "may.csv": tagAndPower, "june.csv": tagAndPower });
    const { user, before, after } = await openCompareTab();
    await before("may.csv");
    await after("june.csv");
    const tag = await screen.findByLabelText("Tag");

    tag.focus();
    await user.selectOptions(tag, "asset_tag");
    expect(screen.getByLabelText("Tag")).toHaveFocus();
    await user.tab();
    expect(screen.getByLabelText("Power (kW)")).toHaveFocus();
    await user.tab();
    expect(screen.getByLabelText("Save these choices as")).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("button", { name: "Save mapping" })).toHaveFocus();
    await user.tab();
    expect(
      screen.getByRole("button", { name: "Compare revisions" }),
    ).toHaveFocus();
  });
});
