import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import ViewEventPage from "@/app/(app)/events/view/page";
import AppLayout from "@/app/(app)/layout";
import TodayPage from "@/app/(app)/page";
import PastPage from "@/app/(app)/past/page";
import ViewProjectPage from "@/app/(app)/projects/view/page";
import type {
  Brief,
  BriefEntry,
  EventDetails,
  Match,
  ProjectMatch,
} from "@/lib/api";

import { address, READY_ACCOUNT, refuse, router, stubApi } from "./world";

const MATCH: Match = {
  id: "m1",
  project_id: "p1",
  project: "Answer checker",
  component: "Lark 3",
  reason: "It uses Lark 3.",
  likely_impact: "A lower cost per answer.",
  uncertainty: "Nobody tested Hindi.",
  status: "new",
};

const ENTRY: BriefEntry = {
  event_id: "e1",
  change_type: "release",
  topics: ["New models"],
  happened_at: "2027-01-04T08:00:00Z",
  summary_only: false,
  sources: [
    {
      source: "Northwind blog",
      attribution: "Northwind Labs",
      title: "Introducing Lark 4",
      url: "https://northwind.example/lark-4",
      published_at: "2027-01-04T08:00:00Z",
      content_level: "full_text",
    },
    {
      source: "Odd feed",
      attribution: "Odd feed",
      title: "Lark 4!",
      url: null,
      published_at: null,
      content_level: "metadata_only",
    },
  ],
  disputed_claims: 1,
  matches: [MATCH],
  rating: null,
  saved: false,
  id: "i1",
  title: "Lark 4 is out",
  summary: "It costs 40% less.",
  reason: "Your project uses Lark 3.",
  next_step: "Compare 50 answers.",
  evidence_limits: null,
  changed_since: false,
};

const BRIEF: Brief = {
  id: "b1",
  brief_date: "2027-01-04",
  entries: [ENTRY],
  videos: [
    {
      id: "v1",
      title: "I rebuilt my app",
      channel: "Build With Dee",
      url: "https://www.youtube.com/watch?v=1",
    },
  ],
};

const EVENT: EventDetails = {
  ...ENTRY,
  what_changed: ENTRY.summary,
  who_it_affects: "Teams on Lark 3",
  brief_id: "b1",
  brief_item_id: "i1",
  brief_date: "2027-01-04",
  claims: [
    {
      statement: "Lark 4 matches Lark 3 on quality.",
      basis: "vendor_statement",
      uncertainty: "Only English was tested.",
      quotes: [
        {
          quote: "scored below Lark 3",
          stance: "contradicts",
          source: "The Model Review",
          title: "Lark 4, tested",
          url: "https://review.example/lark-4",
        },
        {
          quote: "it matches Lark 3",
          stance: "supports",
          source: "Northwind blog",
          title: "Introducing Lark 4",
          url: "https://northwind.example/lark-4",
        },
      ],
    },
  ],
};

const press = (name: string) =>
  userEvent.click(screen.getByRole("button", { name }));

function open(
  Page: () => React.ReactNode,
  routes: Parameters<typeof stubApi>[0],
) {
  const calls = stubApi({ "GET /account": () => READY_ACCOUNT, ...routes });
  render(
    <AppLayout>
      <Page />
    </AppLayout>,
  );
  return calls;
}

test("a brief says what changed, why, from where and what to do", async () => {
  const calls = open(TodayPage, {
    "GET /briefs/latest": () => BRIEF,
    "POST /events/e1/opened": () => undefined,
  });
  const entry = within(await screen.findByRole("article"));
  entry.getByRole("heading", { name: "Lark 4 is out" });
  entry.getByText("It costs 40% less.");
  entry.getByText("Your project uses Lark 3.");
  entry.getByText("Compare 50 answers.");
  entry.getByText(/disagree on one point/);
  entry.getByText("A lower cost per answer.");
  entry.getByText("Nobody tested Hindi.");
  expect(
    entry.getByRole("link", { name: "Northwind blog" }).getAttribute("href"),
  ).toBe("https://northwind.example/lark-4");
  // An address that is not a web page is only a name.
  entry.getByText("Odd feed");
  expect(entry.queryByRole("link", { name: "Odd feed" })).toBeNull();
  expect(calls.map(({ route }) => route)).toContain("POST /events/e1/opened");

  // Videos are apart from the ranked changes.
  const videos = within(screen.getByRole("region", { name: "New videos" }));
  videos.getByRole("link", { name: "I rebuilt my app" });
  videos.getByRole("link", { name: /Terms of Service/ });
});

test("rates, takes it back, saves and skips", async () => {
  const calls = open(TodayPage, {
    "GET /briefs/latest": () => ({
      ...BRIEF,
      entries: [{ ...ENTRY, matches: [] }],
    }),
    "PUT /events/e1/rating": () => undefined,
    "DELETE /events/e1/rating": () => undefined,
    "PUT /events/e1/saved": () => undefined,
  });
  await screen.findByRole("article");
  const pressed = (name: string) =>
    screen.getByRole("button", { name }).getAttribute("aria-pressed");

  await press("Not relevant");
  expect(calls.at(-1)?.body).toEqual({
    rating: "not_relevant",
    brief_item_id: "i1",
  });
  expect(pressed("Not relevant")).toBe("true");
  await press("Not relevant");
  expect(calls.at(-1)?.route).toBe("DELETE /events/e1/rating");
  expect(pressed("Not relevant")).toBe("false");

  await press("Save Lark 4 is out");
  expect(pressed("Save Lark 4 is out")).toBe("true");

  await press("Skip");
  expect(screen.queryByText("It costs 40% less.")).toBeNull();
  // The button that was pressed is gone, so the focus moves to the way back.
  const undo = screen.getByRole("button", { name: /Undo skipping/ });
  expect(document.activeElement).toBe(undo);
  await userEvent.click(undo);
  screen.getByText("It costs 40% less.");
});

test("a rating that was not saved is not shown as saved", async () => {
  open(TodayPage, {
    "GET /briefs/latest": () => ({
      ...BRIEF,
      entries: [{ ...ENTRY, matches: [] }],
    }),
    "PUT /events/e1/rating": () => refuse(500, "Try again in a minute."),
  });
  await screen.findByRole("article");
  await press("Relevant");
  await screen.findByText("Try again in a minute.");
  expect(
    screen
      .getByRole("button", { name: "Relevant" })
      .getAttribute("aria-pressed"),
  ).toBe("false");
});

test("the evidence shows each quote, its label and who disagrees", async () => {
  address.query = "id=e1";
  const calls = open(ViewEventPage, {
    "GET /events/e1": () => EVENT,
    "POST /events/e1/opened": () => undefined,
    "PUT /recommendations/m1/status": () => undefined,
  });
  const claim = within(await screen.findByRole("article"));
  claim.getByText("The maker’s own statement");
  claim.getByText("Sources disagree");
  claim.getByText("Only English was tested.");
  const quotes = claim.getAllByRole("figure").map((quote) => quote.textContent);
  expect(quotes).toEqual([
    "“it matches Lark 3”Northwind blog",
    "“scored below Lark 3”Says otherwise: The Model Review",
  ]);
  const sources = within(screen.getByRole("region", { name: "Sources" }));
  sources.getByText(/by Northwind Labs.*read in full/);
  sources.getByText(/only the title read/);

  await userEvent.selectOptions(
    screen.getByLabelText("Your decision on Answer checker"),
    "Accepted",
  );
  expect(calls.at(-1)?.body).toEqual({ status: "accepted" });
});

const FILTERS = {
  topics: [{ value: "models", name: "New models" }],
  sources: [{ value: "s1", name: "Northwind blog" }],
  projects: [{ value: "p1", name: "Answer checker" }],
};

test("past briefs load further back when asked", async () => {
  const calls = open(PastPage, {
    "GET /events/filters": () => FILTERS,
    "GET /briefs": () => ({
      briefs: [{ id: "b1", brief_date: "2027-01-04", titles: ["Lark 4"] }],
      more: true,
    }),
  });
  await screen.findByRole("link", { name: /January 4/ });
  stubApi({
    "GET /briefs": () => ({
      briefs: [{ id: "b0", brief_date: "2027-01-03", titles: [] }],
      more: false,
    }),
  });
  await press("Show more");
  await screen.findByRole("link", { name: /January 3/ });
  screen.getByRole("link", { name: /January 4/ });
  expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  expect(calls.filter(({ route }) => route === "GET /briefs")).toHaveLength(1);
});

test("search goes into the address, and the address into the search", async () => {
  address.query = "q=lark&topic=models&other=1";
  const calls = open(PastPage, {
    "GET /events/filters": () => FILTERS,
    "GET /events": () => ({ results: [], more: false }),
  });
  await screen.findByText(/Nothing in your briefs matches/);
  expect(calls.find(({ route }) => route === "GET /events")?.query).toBe(
    "?q=lark&topic=models&page=1",
  );
  const topic = await screen.findByLabelText<HTMLSelectElement>("Topic");
  await expect.poll(() => topic.isConnected && topic.value).toBe("models");

  const words = screen.getByLabelText("Search your briefs");
  await userEvent.clear(words);
  await userEvent.type(words, "relay & co");
  await userEvent.selectOptions(screen.getByLabelText("Project"), "p1");
  await press("Search");
  expect(router.push).toHaveBeenCalledWith(
    "/past?q=relay+%26+co&topic=models&project=p1",
  );
});

test("a project lists its matches with their history", async () => {
  let match: ProjectMatch = {
    ...MATCH,
    status: "seen",
    event_id: "e1",
    title: "Lark 4 is out",
    found_at: "2027-01-04T08:00:00Z",
    history: [{ status: "seen", at: "2027-01-05T08:00:00Z" }],
  };
  address.query = "id=p1";
  open(ViewProjectPage, {
    "GET /projects/p1": () => ({
      id: "p1",
      name: "Answer checker",
      goal: "Mark answers",
      constraints: null,
      environment: null,
      components: [{ name: "Lark", version: "3" }],
    }),
    "GET /projects/p1/matches": () => [match],
    "PUT /recommendations/m1/status": () => {
      match = {
        ...match,
        status: "ignored",
        history: [
          ...match.history,
          { status: "ignored", at: "2027-01-06T08:00:00Z" },
        ],
      };
    },
  });
  const open_ = await screen.findByRole("region", { name: "To decide" });
  within(open_).getByText(/^Seen .*5/);
  await userEvent.selectOptions(
    screen.getByLabelText("Your decision on Lark 4 is out"),
    "Ignored",
  );
  const decided = await screen.findByRole("region", { name: "Decided" });
  within(decided).getByText(/^Ignored .*6/);
  expect(screen.queryByRole("region", { name: "To decide" })).toBeNull();
});
