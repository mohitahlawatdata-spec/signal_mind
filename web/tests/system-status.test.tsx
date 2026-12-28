import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { SystemStatus } from "@/app/system-status";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("says so when everything works", async () => {
  const fetch = vi.fn(async () =>
    Response.json({
      status: "ok",
      database: "ok",
      worker: "ok",
      version: null,
    }),
  );
  vi.stubGlobal("fetch", fetch);
  render(<SystemStatus />);
  await screen.findByText("All systems are working.");
  expect(fetch).toHaveBeenCalledWith(
    "http://localhost:8000/health",
    expect.anything(),
  );
});

test("names the database when only the database is down", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json(
      { status: "error", database: "unreachable", worker: "unknown" },
      { status: 503 },
    ),
  );
  render(<SystemStatus />);
  await screen.findByText(
    "The API is running, but it cannot reach the database.",
  );
});

test("names the worker when only the worker has stopped", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json(
      { status: "error", database: "ok", worker: "stopped" },
      { status: 503 },
    ),
  );
  render(<SystemStatus />);
  await screen.findByText(/the background worker has stopped/);
});

test("says so when the API does not answer", async () => {
  vi.stubGlobal("fetch", async () => {
    throw new TypeError("Failed to fetch");
  });
  render(<SystemStatus />);
  await screen.findByText("The API cannot be reached.");
});
