// The notice above the page: the page's own, for a public demo, or the words of whoever runs
// the installation.
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

/** Answer the configuration with these minutes, and every list with nothing. */
function serve(retentionMinutes: number) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const body = String(input).endsWith("/api/v1/config")
        ? { auth_required: false, retention_minutes: retentionMinutes }
        : [];
      return Promise.resolve(
        new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    }),
  );
}

describe("the notice of a public demo", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("is a sentence of the page, with the minutes that the server reports", async () => {
    vi.stubEnv("VITE_PUBLIC_DEMO", "true");
    serve(30);
    render(<App />);

    // Nothing is said before the server has answered, so the number never changes on screen.
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
    expect(await screen.findByRole("note")).toHaveTextContent(
      "Public demo. Uploads stay private to your browser session and are deleted after 30 minutes. Never upload a real asset register; use the sample files.",
    );
  });

  it("names one minute as one", async () => {
    vi.stubEnv("VITE_PUBLIC_DEMO", "true");
    serve(1);
    render(<App />);

    expect(await screen.findByRole("note")).toHaveTextContent("are deleted after 1 minute. Never");
  });

  it("has no number when the server keeps the runs", async () => {
    vi.stubEnv("VITE_PUBLIC_DEMO", "true");
    serve(0);
    render(<App />);

    expect(await screen.findByRole("note")).toHaveTextContent(
      "Public demo. Uploads stay private to your browser session. Never upload a real asset register; use the sample files.",
    );
  });

  it("gives way to the sentence of whoever runs the installation, shown as written", async () => {
    vi.stubEnv("VITE_PUBLIC_DEMO", "true");
    vi.stubEnv("VITE_DEMO_NOTICE", "Sitio de pruebas. Solo datos ficticios.");
    serve(30);
    render(<App />);

    const note = await screen.findByRole("note");
    expect(note).toHaveTextContent("Sitio de pruebas. Solo datos ficticios.");
    expect(note).toHaveAttribute("dir", "auto");
    expect(screen.getAllByRole("note")).toHaveLength(1);
  });

  it("is not shown by a build that does not ask for it", async () => {
    vi.stubEnv("VITE_PUBLIC_DEMO", "false");
    serve(30);
    render(<App />);

    expect(await screen.findByText("No runs yet")).toBeInTheDocument();
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });
});
