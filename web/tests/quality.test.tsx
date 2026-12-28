import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import AppLayout from "@/app/(app)/layout";
import QualityPage from "@/app/(app)/quality/page";
import type { ClaimSample, Gate, QualityReport, Week } from "@/lib/api";

import { READY_ACCOUNT, refuse, stubApi } from "./world";

const WEEK: Week = {
  starts_at: "2027-01-04T00:00:00Z",
  is_over: true,
  readers: 4,
  relevant: { count: 41, out_of: 52 },
  came_back: { count: 0, out_of: 0 },
  on_time: { count: 199, out_of: 200 },
  summary_only: { count: 3, out_of: 60 },
  model_cost_usd: "3.100000",
  cost_per_reader_usd: "0.775",
};
const gate = (key: Gate["key"], target: number): Gate => ({
  key,
  target,
  results: [],
  state: "not_measured",
  wrong_merges: null,
});
const REPORT: QualityReport = {
  gates: [
    {
      ...gate("relevance", 0.8),
      results: [{ count: 90, out_of: 100 }],
      state: "met",
    },
    {
      ...gate("duplicates", 0.7),
      results: [{ count: 60, out_of: 105 }],
      state: "missed",
      wrong_merges: 2,
    },
    gate("claims", 0.95),
    gate("retention", 0.5),
    {
      ...gate("on_time", 0.95),
      results: [
        { count: 19, out_of: 20 },
        { count: 9, out_of: 10 },
      ],
      state: "missed",
    },
  ],
  weeks: [
    {
      ...WEEK,
      starts_at: "2027-01-11T00:00:00Z",
      is_over: false,
      cost_per_reader_usd: null,
    },
    WEEK,
  ],
  claims: null,
};
const claim = (id: string, statement: string) => ({
  id,
  event_title: "Relay SDK 2.4.1",
  statement,
  uncertainty: null,
  quotes: [
    {
      quote: "Fixes a bug that wrote tokens to logs.",
      source: "Relay",
      title: "Release notes",
      url: "https://relay.example/notes",
    },
  ],
  verdict: null,
});
const SAMPLE: ClaimSample = {
  name: "Live events, 14 January 2027",
  made_at: "2027-01-14T12:00:00Z",
  claims: [claim("c1", "Tokens went to logs."), claim("c2", "It is fixed.")],
};
const REVIEWER = { ...READY_ACCOUNT, reviewer: true };

const openQuality = () =>
  render(
    <AppLayout>
      <QualityPage />
    </AppLayout>,
  );
const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));

test("only the reviewer finds the page, and only they can open it", async () => {
  const calls = stubApi({ "GET /account": () => READY_ACCOUNT });
  openQuality();
  await screen.findByText("Only the reviewer can open this");
  expect(screen.queryByRole("link", { name: "Quality" })).toBeNull();
  expect(calls).toHaveLength(1);
});

test("the weekly report shows each share with its counts", async () => {
  stubApi({
    "GET /account": () => REVIEWER,
    "GET /quality/weeks": () => REPORT,
    "GET /quality/claims": () => null,
  });
  openQuality();
  const row = async (name: RegExp) =>
    within(await screen.findByRole("row", { name }))
      .getAllByRole("cell")
      .map((cell) => cell.textContent);
  // 78.8% must not look like it nearly rounds up to the target.
  expect(await row(/^Relevant/)).toEqual(["78%41 of 52", "78%41 of 52"]);
  expect(await row(/^Came back/)).toEqual(["None yet", "None yet"]);
  expect(await row(/^Cost per reader/)).toEqual(["–", "$0.78"]);
  expect(
    screen
      .getAllByRole("columnheader")
      .map((header) => header.textContent)
      .filter(Boolean),
  ).toEqual(["11 Jan" + "so far", "4 Jan"]);
});

test("each target says where it stands, and what was not measured", async () => {
  stubApi({
    "GET /account": () => REVIEWER,
    "GET /quality/weeks": () => REPORT,
    "GET /quality/claims": () => null,
  });
  openQuality();
  await screen.findByText(/1 of 5 targets are met/);
  const item = (name: string) =>
    within(screen.getByRole("heading", { name }).closest("li") as HTMLElement);
  item("Relevant news").getByText("Met");
  item("Repeats merged").getByText(/57% \(60 of 105\).*by mistake: 2/);
  item("Claims backed by a source").getByText("Not measured yet");
  item("Claims backed by a source").getByText(/No results/);
  item("Briefs on time").getByText(/95%.*and the week before 90%/);
});

test("claims are checked one after another", async () => {
  const calls = stubApi({
    "GET /account": () => REVIEWER,
    "GET /quality/weeks": () => REPORT,
    "GET /quality/claims": () => SAMPLE,
    "PUT /quality/claims/c1": () => null,
    "PUT /quality/claims/c2": () => null,
  });
  openQuality();
  await screen.findByRole("heading", { name: "Tokens went to logs." });
  expect(screen.getByRole("link", { name: "Release notes" })).toHaveProperty(
    "href",
    "https://relay.example/notes",
  );
  await press("Yes");
  const next = await screen.findByRole("heading", { name: "It is fixed." });
  expect(document.activeElement).toBe(next);
  await press("Not sure");
  await screen.findByText(/2 of 2 checked, 50% of them supported/);
  expect(
    calls.filter(({ route }) => route.startsWith("PUT")).map((c) => c.body),
  ).toEqual([{ verdict: "supported" }, { verdict: "unsure" }]);

  await press("Previous");
  const yes = screen.getByRole("button", { name: "Yes" });
  expect(yes.getAttribute("aria-pressed")).toBe("true");
});

test("a check that was not saved says so, and stays on the claim", async () => {
  stubApi({
    "GET /account": () => REVIEWER,
    "GET /quality/weeks": () => REPORT,
    "GET /quality/claims": () => SAMPLE,
    "PUT /quality/claims/c1": () =>
      refuse(404, "This claim is not here any more."),
  });
  openQuality();
  await press("No");
  await screen.findByText("This claim is not here any more.");
  screen.getByRole("heading", { name: "Tokens went to logs." });
  screen.getByText(/0 of 2 checked/);
});

test("the first sample is taken at a press", async () => {
  let taken = false;
  stubApi({
    "GET /account": () => REVIEWER,
    "GET /quality/weeks": () => REPORT,
    "GET /quality/claims": () => (taken ? SAMPLE : null),
    "POST /quality/claims": () => {
      taken = true;
      return SAMPLE;
    },
  });
  openQuality();
  await screen.findByText("No sample yet");
  await press("Take a sample");
  await screen.findByRole("heading", { name: "Tokens went to logs." });
});
