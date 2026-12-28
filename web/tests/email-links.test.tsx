import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import AppLayout from "@/app/(app)/layout";
import SettingsPage from "@/app/(app)/settings/page";
import RatePage from "@/app/email/rate/page";
import UnsubscribePage from "@/app/email/unsubscribe/page";

import { READY_ACCOUNT, refuse, stubApi, supabase } from "./world";

const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));

test("rates a story without signing in, and only when a button is pressed", async () => {
  supabase.getSession.mockResolvedValue({ data: { session: null } });
  window.location.hash = "#key=k1&item=i1&rating=relevant";
  const calls = stubApi({
    "POST /email/item": () => ({ title: "Lark 4 is out", rating: null }),
    "POST /email/rate": () => undefined,
  });
  render(<RatePage />);
  await screen.findByText("Lark 4 is out");
  expect(calls.map(({ route }) => route)).toEqual(["POST /email/item"]);
  await press("Relevant");
  await screen.findByText(/Saved as relevant/);
  await press("Not relevant");
  await screen.findByText(/Saved as not relevant/);
  expect(calls.slice(1).map(({ body, token }) => [body, token])).toEqual([
    [{ key: "k1", item_id: "i1", rating: "relevant" }, null],
    [{ key: "k1", item_id: "i1", rating: "not_relevant" }, null],
  ]);
});

test("explains a link that does not work", async () => {
  window.location.hash = "#key=k1&item=i1&rating=relevant";
  stubApi({
    "POST /email/item": () => refuse(404, "This link does not work."),
  });
  render(<RatePage />);
  await screen.findByText("This link does not work.");
});

test("unsubscribes on a press, and offers the way back", async () => {
  window.location.hash = "#key=k1";
  const calls = stubApi({
    "POST /email/switch": ({ on }: { on: boolean }) => ({
      status: on ? "ok" : "unsubscribed",
    }),
  });
  render(<UnsubscribePage />);
  await screen.findByText("Stop the brief emails?");
  expect(calls).toEqual([]);
  await press("Unsubscribe");
  await screen.findByText("You are unsubscribed");
  await press("Start them again");
  await screen.findByText("Your briefs are on again");
  expect(calls.map(({ body }) => body)).toEqual([
    { key: "k1", on: false },
    { key: "k1", on: true },
  ]);
});

test("switches emails off and on in settings", async () => {
  stubApi({
    "GET /account": () => READY_ACCOUNT,
    "GET /topics": () => [],
    "PUT /account/emails": ({ on }: { on: boolean }) => ({
      ...READY_ACCOUNT,
      email_status: on ? "ok" : "unsubscribed",
      next_brief_at: null,
    }),
  });
  render(
    <AppLayout>
      <SettingsPage />
    </AppLayout>,
  );
  await press("Stop the emails");
  await screen.findByText(/Emails are off/);
  await press("Start the emails again");
  await screen.findByText(/Your briefs go to asha@example.com/);
});
