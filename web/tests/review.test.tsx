import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import AppLayout from "@/app/(app)/layout";
import ReviewPage from "@/app/(app)/review/page";
import type { HeldBrief } from "@/lib/api";

import { READY_ACCOUNT, refuse, stubApi } from "./world";

const BRIEF: HeldBrief = {
  id: "b1",
  workspace_id: "w1",
  reader: "ben@example.com",
  job_role: "Founder",
  status: "in_review",
  send_at: "2027-01-05T13:00:00Z",
  time_zone: "America/New_York",
  items: [
    {
      id: "i1",
      kind: "event",
      title: "Relay SDK 2.4.1",
      summary: "Tokens no longer go to logs.",
      reason: "You use Relay SDK 2.3.",
      next_step: "Upgrade.",
      evidence_limits: null,
      match: {
        project: "Support assistant",
        component: "Relay SDK 2.3",
        likely_impact: "Tokens may be in your logs.",
        uncertainty: "Which settings matter.",
      },
      sources: [
        {
          title: "Release notes",
          url: "https://relay.example/notes",
          attribution: "Relay",
        },
      ],
      claims: [
        {
          statement: "Tokens went to logs.",
          basis: "vendor_statement",
          uncertainty: null,
          quotes: [
            { text: "Fixes a bug", stance: "supports", source: "Relay" },
          ],
        },
      ],
    },
    {
      id: "i2",
      kind: "video",
      title: "A video",
      summary: null,
      reason: null,
      next_step: null,
      evidence_limits: null,
      match: null,
      sources: [
        {
          title: "A video",
          url: "https://video.example/1",
          attribution: "Dee",
        },
      ],
      claims: [],
    },
  ],
};

const openReview = () =>
  render(
    <AppLayout>
      <ReviewPage />
    </AppLayout>,
  );
const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));

const REVIEWER = { ...READY_ACCOUNT, reviewer: true };

test("only the reviewer finds the page", async () => {
  const calls = stubApi({ "GET /account": () => READY_ACCOUNT });
  openReview();
  await screen.findByText("Only the reviewer can open this");
  expect(screen.queryByRole("link", { name: "Review" })).toBeNull();
  expect(calls.map(({ route }) => route)).toEqual(["GET /account"]);
});

test("one press approves, and the approval can be taken back", async () => {
  let status: HeldBrief["status"] = "in_review";
  const calls = stubApi({
    "GET /account": () => REVIEWER,
    "GET /reviews": () => [{ ...BRIEF, status }],
    "PUT /reviews/w1/b1": ({ decision }: { decision: string }) => {
      status = decision === "approve" ? "ready" : "in_review";
    },
  });
  openReview();
  await screen.findByText("1 brief waits for you.", { exact: false });
  screen.getByRole("link", { name: "Review" });
  // The reviewer is in UTC, the reader in New York.
  await screen.findByText(/1:00.*8:00.*for them/);
  await press("Approve: ben@example.com");
  await screen.findByText("Nothing to review");
  await press("Take back: ben@example.com");
  await screen.findByText("1 brief waits for you.", { exact: false });
  const decisions = calls.filter(({ route }) => route.startsWith("PUT"));
  expect(decisions.map(({ body }) => body)).toEqual([
    { decision: "approve" },
    { decision: "hold" },
  ]);
});

test("dropping asks once more, and moving away cancels it", async () => {
  let items = BRIEF.items;
  const calls = stubApi({
    "GET /account": () => REVIEWER,
    "GET /reviews": () => [{ ...BRIEF, items }],
    "DELETE /reviews/w1/b1/items/i2": () => {
      items = items.slice(0, 1);
    },
  });
  openReview();
  await press("Drop: A video");
  await userEvent.tab();
  await press("Drop: A video");
  expect(calls.some(({ route }) => route.startsWith("DELETE"))).toBe(false);
  await press("Yes, drop it: A video");
  await expect.poll(() => screen.queryByText("A video")).toBeNull();
  // A video is only a link, so there is nothing to edit.
  expect(screen.getAllByRole("button", { name: /^Edit/ })).toHaveLength(1);
});

test("edits an item, and cannot approve while the change is unsaved", async () => {
  let items = BRIEF.items;
  const calls = stubApi({
    "GET /account": () => REVIEWER,
    "GET /reviews": () => [{ ...BRIEF, items }],
    "PUT /reviews/w1/b1/items/i1": (change: { title: string }) => {
      items = items.map((item) =>
        item.id === "i1" ? { ...item, title: change.title } : item,
      );
    },
  });
  openReview();
  await press("Edit: Relay SDK 2.4.1");
  const approve = screen.getByRole("button", { name: /^Approve/ });
  expect(approve).toHaveProperty("disabled", true);
  const title = screen.getByLabelText("Title");
  await userEvent.clear(title);
  await userEvent.type(title, "Upgrade Relay");
  await press("Save");
  await screen.findByRole("heading", { name: "Upgrade Relay" });
  expect(approve).toHaveProperty("disabled", false);
  expect(calls.at(-2)?.body).toMatchObject({
    title: "Upgrade Relay",
    likely_impact: "Tokens may be in your logs.",
  });
});

test("says why an approval was refused", async () => {
  stubApi({
    "GET /account": () => REVIEWER,
    "GET /reviews": () => [BRIEF],
    "PUT /reviews/w1/b1": () => refuse(409, "The time has passed."),
  });
  openReview();
  await press("Approve: ben@example.com");
  const alert = await screen.findByRole("alert");
  within(alert).getByText("The time has passed.");
});
