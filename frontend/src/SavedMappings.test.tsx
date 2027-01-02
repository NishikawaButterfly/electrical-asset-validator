import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { InspectionResult } from "./types/api";

interface Saved {
  id: string;
  name: string;
  mapping: Record<string, string>;
  created_at: string;
  updated_at: string;
}

interface SaveRequest {
  name: string;
  mapping: Record<string, string>;
  replace?: boolean;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function savedAs(name: string, mapping: Record<string, string>): Saved {
  const time = "2026-07-30T09:30:00Z";
  return { id: `id of ${name}`, name, mapping, created_at: time, updated_at: time };
}

// What the API answers for a file with these headers, null for one that it
// does not recognize, and without the fields in "missing".
function inspectionOf(
  headers: Record<string, string | null>,
  missing: string[],
): InspectionResult {
  return {
    filename: "register.csv",
    columns: Object.entries(headers).map(([header, canonical_field]) => ({
      header,
      canonical_field,
    })),
    unmatched_canonical_fields: missing,
  };
}

// A server that keeps saved mappings as the API does, and answers each
// inspection by the name of the file.
function stubApi({
  inspections,
  saved = [],
  config = { auth_required: false, retention_minutes: 0 },
}: {
  inspections: Record<string, InspectionResult>;
  saved?: Saved[];
  config?: { auth_required: boolean; retention_minutes: number };
}) {
  const state = {
    saved: [...saved],
    refuse: null as Response | null,
    // Answers the list in place of the server.
    list: null as (() => Promise<Response>) | null,
  };
  const saves: SaveRequest[] = [];
  const runs: Array<Record<string, unknown>> = [];

  const answer = (
    path: string,
    init?: RequestInit,
  ): Response | Promise<Response> => {
    const method = init?.method ?? "GET";
    if (path === "/config") return json(config);
    if (path === "/inspections") {
      const file = (init?.body as FormData).get("file") as File;
      return json(inspections[file.name]);
    }
    if (path.startsWith("/mappings")) {
      if (state.refuse) return state.refuse.clone();
      if (method === "GET") return state.list?.() ?? json(state.saved);
      if (method === "DELETE") {
        const id = decodeURIComponent(path.replace("/mappings/", ""));
        if (!state.saved.some((item) => item.id === id)) {
          return json({ detail: "Saved mapping not found." }, 404);
        }
        state.saved = state.saved.filter((item) => item.id !== id);
        return new Response(null, { status: 204 });
      }
      const request = JSON.parse(init?.body as string) as SaveRequest;
      saves.push(request);
      const existing = state.saved.find((item) => item.name === request.name);
      if (existing && !request.replace) {
        const detail = `A mapping named '${request.name}' is already saved.`;
        return json({ detail }, 409);
      }
      const item = savedAs(request.name, request.mapping);
      state.saved = [...state.saved.filter((other) => other !== existing), item];
      return json(item, existing ? 200 : 201);
    }
    if (method === "POST") {
      const sent: Record<string, unknown> = {};
      (init?.body as FormData).forEach((value, field) => {
        if (typeof value === "string") sent[field] = JSON.parse(value);
      });
      runs.push(sent);
      return json({ detail: "Stopped here." }, 400);
    }
    return json([]);
  };

  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
      Promise.resolve(answer(String(input).replace(/^.*\/api\/v1/, ""), init)),
    ),
  );
  return { state, saves, runs };
}

const received = inspectionOf(
  { Tag: null, "Voltage (V)": null, "Asset Name": "asset_name" },
  ["asset_tag", "voltage_v"],
);
const blockC = savedAs("Block C", { Tag: "asset_tag", "Voltage (V)": "voltage_v" });

async function openValidation(name = "july.csv") {
  const user = userEvent.setup();
  render(<App />);
  await user.upload(
    screen.getByLabelText("Asset register"),
    new File(["fictional"], name, { type: "text/csv" }),
  );
  await screen.findByText("Map unrecognized columns");
  return user;
}

async function openComparison(before: string, after?: string) {
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole("tab", { name: /Compare revisions/ }));
  for (const [label, name] of [
    ["Before revision", before],
    ["After revision", after],
  ]) {
    if (!label || !name) continue;
    await user.upload(
      screen.getByLabelText(label),
      new File(["fictional"], name, { type: "text/csv" }),
    );
  }
  await screen.findByText("Map unrecognized columns");
  return user;
}

const click = async (user: ReturnType<typeof userEvent.setup>, name: string) =>
  user.click(await screen.findByRole("button", { name }));

describe("Saved column mappings", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("saves the choices under a name and applies them to the next file", async () => {
    const server = stubApi({
      inspections: { "july.csv": received, "august.csv": received },
    });
    const user = await openValidation();
    expect(screen.queryByLabelText("Saved mapping")).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await user.selectOptions(screen.getByLabelText("Voltage (V)"), "voltage_v");
    await user.type(screen.getByLabelText("Save these choices as"), "Block C");
    await click(user, "Save mapping");
    expect(await screen.findByText("Saved “Block C”.")).toHaveRole("status");
    expect(server.saves).toEqual([
      { name: "Block C", mapping: blockC.mapping, replace: false, panel_types: [] },
    ]);

    await user.upload(
      screen.getByLabelText("Asset register"),
      new File(["fictional"], "august.csv", { type: "text/csv" }),
    );
    expect(
      await screen.findByText("“Block C” fits this file. Apply it to use it."),
    ).toHaveRole("status");
    // It is offered, and nothing is chosen until it is applied.
    expect(screen.getByLabelText("Tag")).toHaveValue("");
    expect(screen.getByLabelText("Saved mapping")).toHaveDisplayValue("Block C");

    await click(user, "Apply mapping");
    expect(
      await screen.findByText(
        "Applied “Block C”: Tag as asset_tag, Voltage (V) as voltage_v.",
      ),
    ).toHaveRole("status");
    expect(screen.getByLabelText("Tag")).toHaveValue("asset_tag");
    expect(screen.getByLabelText("Voltage (V)")).toHaveValue("voltage_v");
    expect(screen.getByText("Every canonical field is covered.")).toBeInTheDocument();
    expect(screen.queryByText(/fits this file/)).not.toBeInTheDocument();

    await click(user, "Run validation");
    await waitFor(() => expect(server.runs).toEqual([{ mapping: blockC.mapping }]));
  });

  it("sends nothing of a saved mapping that was not applied", async () => {
    const server = stubApi({
      inspections: { "july.csv": received },
      saved: [blockC],
    });
    const user = await openValidation();
    await screen.findByText(/fits this file/);
    await click(user, "Run validation");
    await waitFor(() => expect(server.runs).toEqual([{}]));
  });

  it("names the saved headers that the file does not have", async () => {
    const server = stubApi({
      inspections: { "july.csv": received },
      saved: [
        savedAs("Site A", {
          tag: "asset_tag",
          "Board No.": "panel_tag",
          "Rated kW": "power_kw",
        }),
      ],
    });
    const user = await openValidation();
    const select = await screen.findByLabelText("Saved mapping");
    expect(select).toHaveValue("");
    expect(screen.queryByText(/fits this file/)).not.toBeInTheDocument();

    await user.selectOptions(select, "Site A");
    await click(user, "Apply mapping");
    expect(
      await screen.findByText(
        "Applied “Site A”: tag as asset_tag. Not in this file: Board No., Rated kW.",
      ),
    ).toHaveRole("status");
    await click(user, "Run validation");
    await waitFor(() =>
      expect(server.runs).toEqual([{ mapping: { Tag: "asset_tag" } }]),
    );
  });

  it("says which choices it replaced and which it could not use", async () => {
    stubApi({
      inspections: {
        "july.csv": inspectionOf(
          { Tag: null, Label: null, Volts: null, Status: "status" },
          ["asset_tag", "voltage_v", "power_kw"],
        ),
      },
      saved: [
        savedAs("Site A", {
          Tag: "asset_tag",
          Volts: "status",
          Status: "panel_tag",
        }),
      ],
    });
    const user = await openValidation();
    await user.selectOptions(screen.getByLabelText("Tag"), "power_kw");
    await user.selectOptions(screen.getByLabelText("Label"), "asset_tag");
    await user.selectOptions(screen.getByLabelText("Volts"), "voltage_v");
    await user.selectOptions(await screen.findByLabelText("Saved mapping"), "Site A");
    await click(user, "Apply mapping");
    expect(
      await screen.findByText(
        "Applied “Site A”: Tag as asset_tag. " +
          "Not used, because this file already has a matching header: " +
          "Volts as status, Status as panel_tag. " +
          "Changed: Tag was power_kw, Label was asset_tag and is not mapped now.",
      ),
    ).toHaveRole("status");
    expect(screen.getByLabelText("Tag")).toHaveValue("asset_tag");
    expect(screen.getByLabelText("Label")).toHaveValue("");
    expect(screen.getByLabelText("Volts")).toHaveValue("voltage_v");
  });

  it("changes nothing when no saved header is in the file, and says so", async () => {
    stubApi({
      inspections: { "july.csv": received },
      saved: [savedAs("Site A", { Label: "asset_tag" })],
    });
    const user = await openValidation();
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await user.selectOptions(await screen.findByLabelText("Saved mapping"), "Site A");
    await click(user, "Apply mapping");
    expect(
      await screen.findByText(
        "“Site A” changes nothing. Not in this file: Label.",
      ),
    ).toHaveRole("status");
    expect(screen.getByLabelText("Tag")).toHaveValue("asset_tag");
  });

  it("does not save a name that is still being composed", async () => {
    const server = stubApi({ inspections: { "july.csv": received } });
    const user = await openValidation();
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    const name = screen.getByLabelText("Save these choices as");
    await user.type(name, "配電盤");

    // Japanese and Chinese are typed by composing, and Enter takes the characters offered.
    fireEvent.keyDown(name, { key: "Enter", isComposing: true });
    // Safari ends the composition first, and tells the same key by its old code.
    fireEvent.keyDown(name, { key: "Enter", keyCode: 229 });
    // The next Enter is about the name, and it is the only one that saves.
    await user.type(name, "{Enter}");

    expect(await screen.findByText("Saved “配電盤”.")).toHaveRole("status");
    expect(server.saves.map(({ name: given }) => given)).toEqual(["配電盤"]);
  });

  it("asks before it replaces a name", async () => {
    const server = stubApi({
      inspections: { "july.csv": received },
      saved: [blockC],
    });
    const user = await openValidation();
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    const name = screen.getByLabelText("Save these choices as");
    // Enter in the name saves the mapping and does not run the validation.
    await user.type(name, "Block C{Enter}");
    const question = await screen.findByRole("group", {
      name: "A mapping named 'Block C' is already saved. Replace it?",
    });
    expect(server.runs).toEqual([]);
    expect(within(question).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(question).not.toBeInTheDocument();
    expect(name).toHaveFocus();
    expect(server.state.saved).toEqual([blockC]);

    // The question is about that name and goes when the name changes.
    await click(user, "Save mapping");
    await screen.findByRole("button", { name: "Replace" });
    await user.type(name, "2");
    expect(screen.queryByRole("button", { name: "Replace" })).not.toBeInTheDocument();
    await user.type(name, "{Backspace}");

    await click(user, "Save mapping");
    await click(user, "Replace");
    expect(await screen.findByText("Saved “Block C”.")).toHaveRole("status");
    expect(server.saves.map(({ replace }) => replace)).toEqual([
      false,
      false,
      false,
      true,
    ]);
    expect(server.state.saved.map(({ mapping }) => mapping)).toEqual([
      { Tag: "asset_tag" },
    ]);
    expect(
      within(screen.getByLabelText("Saved mapping")).getAllByRole("option"),
    ).toHaveLength(2);
  });

  it("lists what the server has after a save", async () => {
    const server = stubApi({
      inspections: { "july.csv": received },
      saved: [
        { ...blockC, id: "expired" },
        savedAs("Site B", { Tag: "asset_tag" }),
      ],
    });
    const user = await openValidation();
    await screen.findByLabelText("Saved mapping");
    // Both are gone, and the page still lists them.
    server.state.saved = [];
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await user.type(screen.getByLabelText("Save these choices as"), "Block C");
    await click(user, "Save mapping");
    await screen.findByText("Saved “Block C”.");
    const select = screen.getByLabelText("Saved mapping");
    expect(
      within(select).getAllByRole("option").map(({ textContent }) => textContent),
    ).toEqual(["Choose a saved mapping", "Block C"]);
    expect(select).toHaveValue("id of Block C");
  });

  it("adds what it saved when the list cannot be loaded again", async () => {
    const server = stubApi({
      inspections: { "july.csv": received },
      saved: [blockC],
    });
    const user = await openValidation();
    await screen.findByLabelText("Saved mapping");
    server.state.list = () =>
      Promise.resolve(json({ detail: "Down for maintenance." }, 503));
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await user.type(screen.getByLabelText("Save these choices as"), "Area 1");
    await click(user, "Save mapping");
    await screen.findByText("Saved “Area 1”.");
    const select = screen.getByLabelText("Saved mapping");
    expect(
      within(select).getAllByRole("option").map(({ textContent }) => textContent),
    ).toEqual(["Choose a saved mapping", "Area 1", "Block C"]);
    expect(select).toHaveDisplayValue("Area 1");
  });

  it("keeps what it saved when the first list comes late", async () => {
    const server = stubApi({ inspections: { "july.csv": received } });
    let answerFirst: (response: Response) => void = () => undefined;
    server.state.list = () =>
      new Promise((resolve) => {
        answerFirst = resolve;
      });
    const user = await openValidation();
    server.state.list = null;
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await user.type(screen.getByLabelText("Save these choices as"), "Block C");
    await click(user, "Save mapping");
    await screen.findByText("Saved “Block C”.");
    await act(async () => {
      answerFirst(json([]));
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(screen.getByLabelText("Saved mapping")).toHaveDisplayValue("Block C");
  });

  it("deletes a mapping after a confirmation and keeps the choices", async () => {
    const server = stubApi({
      inspections: { "july.csv": received },
      saved: [blockC],
    });
    const user = await openValidation();
    await click(user, "Apply mapping");
    await click(user, "Delete mapping");
    const question = await screen.findByRole("group", {
      name: "Delete the saved mapping “Block C”?",
    });
    expect(within(question).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(question).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete mapping" })).toHaveFocus();
    expect(server.state.saved).toEqual([blockC]);

    await click(user, "Delete mapping");
    await click(user, "Delete");
    expect(await screen.findByText("Deleted “Block C”.")).toHaveRole("status");
    expect(server.state.saved).toEqual([]);
    expect(screen.queryByLabelText("Saved mapping")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Save these choices as")).toHaveFocus();
    expect(screen.getByLabelText("Tag")).toHaveValue("asset_tag");
  });

  it("shows what the server refuses", async () => {
    const server = stubApi({
      inspections: { "july.csv": received },
      saved: [blockC],
    });
    const user = await openValidation();
    await user.type(screen.getByLabelText("Save these choices as"), "Block D");
    await click(user, "Save mapping");
    expect(await screen.findByText("Map a column first.")).toHaveRole("status");
    expect(server.saves).toEqual([]);

    server.state.saved = [];
    await click(user, "Delete mapping");
    await click(user, "Delete");
    expect(await screen.findByText("Saved mapping not found.")).toHaveRole("status");
    expect(screen.queryByLabelText("Saved mapping")).not.toBeInTheDocument();

    const detail = "No more than 50 mappings can be saved. Delete one first.";
    server.state.refuse = json({ detail }, 422);
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await click(user, "Save mapping");
    expect(await screen.findByText(detail)).toHaveRole("status");
  });

  it("maps by hand when the saved mappings cannot be loaded", async () => {
    const server = stubApi({ inspections: { "july.csv": received } });
    server.state.refuse = json({ detail: "Down for maintenance." }, 503);
    const user = await openValidation();
    expect(
      await screen.findByText(
        "The saved mappings could not be loaded. Down for maintenance.",
      ),
    ).toHaveRole("status");
    await user.selectOptions(screen.getByLabelText("Tag"), "asset_tag");
    await click(user, "Run validation");
    await waitFor(() =>
      expect(server.runs).toEqual([{ mapping: { Tag: "asset_tag" } }]),
    );
  });

  it("says who shares the mappings and how long they are kept", async () => {
    const inspections = { "july.csv": received };
    stubApi({ inspections });
    await openValidation();
    expect(
      await screen.findByText("Saved mappings belong to this browser session."),
    ).toBeInTheDocument();
    cleanup();

    window.localStorage.setItem("eav_api_token", "alpha-token");
    stubApi({ inspections, config: { auth_required: true, retention_minutes: 30 } });
    await openValidation();
    expect(
      await screen.findByText(
        "Everyone with this API token shares its saved mappings. " +
          "This server deletes a mapping 30 minutes after it was last saved.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByLabelText("Save these choices as"),
    ).toHaveAccessibleDescription(/^Everyone with this API token/);
  });

  it.each([
    ["a validation", () => openValidation()],
    ["a comparison", () => openComparison("july.csv")],
  ])("asks again when another token is used in %s", async (_, open) => {
    window.localStorage.setItem("eav_api_token", "alpha-token");
    const server = stubApi({
      inspections: { "july.csv": received },
      saved: [blockC],
      config: { auth_required: true, retention_minutes: 0 },
    });
    const user = await open();
    await screen.findByLabelText("Saved mapping");
    server.state.saved = [savedAs("Site B", { Tag: "asset_tag" })];
    await user.clear(screen.getByLabelText("API token"));
    await user.type(screen.getByLabelText("API token"), "beta-token");
    await click(user, "Update token");
    expect(await screen.findByRole("option", { name: "Site B" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Block C" })).not.toBeInTheDocument();
  });

  it("offers for each file of a comparison the mapping that fits it", async () => {
    const server = stubApi({
      inspections: {
        "may.csv": inspectionOf({ Tag: null }, ["asset_tag"]),
        "june.csv": inspectionOf({ "Equipment ID": null }, ["asset_tag"]),
      },
      saved: [
        savedAs("New tool", { "Equipment ID": "asset_tag" }),
        savedAs("Old tool", { Tag: "asset_tag" }),
      ],
    });
    const user = await openComparison("may.csv", "june.csv");
    expect(
      await screen.findByText(
        "“New tool” fits the after file. “Old tool” fits the before file. " +
          "Apply one to use it.",
      ),
    ).toHaveRole("status");

    await click(user, "Apply mapping");
    expect(
      await screen.findByText(
        "Applied “New tool”: Equipment ID as asset_tag. " +
          "Not in the before file: Equipment ID.",
      ),
    ).toHaveRole("status");
    await user.selectOptions(screen.getByLabelText("Saved mapping"), "Old tool");
    await click(user, "Apply mapping");
    // Each file has its own asset_tag, so the first choice stays.
    expect(
      await screen.findByText(
        "Applied “Old tool”: Tag as asset_tag. Not in the after file: Tag.",
      ),
    ).toHaveRole("status");

    await click(user, "Compare revisions");
    await waitFor(() =>
      expect(server.runs).toEqual([
        {
          before_mapping: { Tag: "asset_tag" },
          after_mapping: { "Equipment ID": "asset_tag" },
        },
      ]),
    );
  });

  it("does not offer again what the second file already uses", async () => {
    stubApi({
      inspections: { "may.csv": received, "june.csv": received },
      saved: [blockC],
    });
    const user = await openComparison("may.csv");
    expect(
      await screen.findByText("“Block C” fits the before file. Apply it to use it."),
    ).toBeInTheDocument();
    await click(user, "Apply mapping");
    await user.upload(
      screen.getByLabelText("After revision"),
      new File(["fictional"], "june.csv", { type: "text/csv" }),
    );
    expect(
      await screen.findByText("Every canonical field is covered."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/fits/)).not.toBeInTheDocument();

    // Undone by hand, it is offered for both.
    await user.selectOptions(screen.getByLabelText("Tag"), "");
    expect(
      screen.getByText("“Block C” fits both files. Apply it to use it."),
    ).toHaveRole("status");
  });

  it("saves the choices of one file of a comparison", async () => {
    const server = stubApi({
      inspections: {
        "may.csv": inspectionOf({ Tag: null }, ["asset_tag"]),
        "june.csv": inspectionOf({ "Equipment ID": null }, ["asset_tag"]),
      },
    });
    const user = await openComparison("may.csv", "june.csv");
    await user.selectOptions(
      await screen.findByLabelText("Tag (before file)"),
      "asset_tag",
    );
    expect(screen.queryByLabelText("Choices to save")).not.toBeInTheDocument();
    await user.selectOptions(
      await screen.findByLabelText("Equipment ID (after file)"),
      "asset_tag",
    );
    await user.selectOptions(screen.getByLabelText("Choices to save"), "after file");
    await user.type(screen.getByLabelText("Save these choices as"), "New tool");
    await click(user, "Save mapping");
    await screen.findByText("Saved “New tool”.");
    expect(server.saves).toEqual([
      { name: "New tool", mapping: { "Equipment ID": "asset_tag" }, replace: false },
    ]);
  });

  it("reaches each control with the keyboard", async () => {
    stubApi({ inspections: { "july.csv": received }, saved: [blockC] });
    const user = await openValidation();
    const saved = await screen.findByLabelText("Saved mapping");
    saved.focus();
    for (const control of [
      screen.getByRole("button", { name: "Apply mapping" }),
      screen.getByRole("button", { name: "Delete mapping" }),
      screen.getByLabelText("Tag"),
      screen.getByLabelText("Voltage (V)"),
      screen.getByLabelText("Save these choices as"),
      screen.getByRole("button", { name: "Save mapping" }),
      screen.getByLabelText("Panel types of this register"),
      screen.getByRole("button", { name: "Run validation" }),
    ]) {
      await user.tab();
      expect(control).toHaveFocus();
    }
  });
});
