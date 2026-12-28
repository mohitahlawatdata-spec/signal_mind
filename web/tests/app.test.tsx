import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import AppLayout from "@/app/(app)/layout";
import TodayPage from "@/app/(app)/page";
import SettingsPage from "@/app/(app)/settings/page";
import { Links } from "@/components/links";
import { ProjectForm } from "@/components/project-form";
import { Sources } from "@/components/sources";
import type { Link, NewLink, Settings, Source } from "@/lib/api";

import {
  NEW_ACCOUNT,
  READY_ACCOUNT,
  refuse,
  router,
  stubApi,
  supabase,
  tellAuth,
} from "./world";

const press = (name: string) =>
  userEvent.click(screen.getByRole("button", { name }));

const openToday = () =>
  render(
    <AppLayout>
      <TodayPage />
    </AppLayout>,
  );

test("shows when the next brief comes, inside the navigation", async () => {
  stubApi({
    "GET /account": () => READY_ACCOUNT,
    "GET /briefs/latest": () => null,
  });
  openToday();
  await screen.findByText(/Tuesday.*5.*8:00/);
  const nav = screen.getByRole("navigation", { name: "Main" });
  const links = within(nav).getAllByRole("link");
  expect(links.map((link) => link.textContent)).toEqual([
    "Today",
    "Past",
    "Projects",
    "Sources",
    "Settings",
  ]);
  expect(links[0]?.getAttribute("aria-current")).toBe("page");
});

test("sends a person who has not finished to onboarding", async () => {
  stubApi({ "GET /account": () => NEW_ACCOUNT });
  openToday();
  await expect.poll(() => router.replace.mock.calls).toEqual([["/welcome"]]);
  expect(screen.queryByRole("navigation")).toBeNull();
});

test("sends a signed-out person to sign in", async () => {
  supabase.getSession.mockResolvedValue({ data: { session: null } });
  openToday();
  await expect.poll(() => router.replace.mock.calls).toEqual([["/sign-in"]]);
});

test("clears a session that the API refuses", async () => {
  stubApi({ "GET /account": () => refuse(401, "Sign in to continue.") });
  openToday();
  await expect.poll(() => router.replace.mock.calls).toEqual([["/sign-in"]]);
  expect(supabase.signOut).toHaveBeenCalled();
});

test("follows a sign-out in another tab", async () => {
  stubApi({
    "GET /account": () => READY_ACCOUNT,
    "GET /briefs/latest": () => null,
  });
  openToday();
  await screen.findByRole("navigation");
  act(() => tellAuth("SIGNED_OUT"));
  expect(router.replace).toHaveBeenCalledWith("/sign-in");
});

test("explains it to a person whose invitation was withdrawn", async () => {
  stubApi({ "GET /account": () => refuse(403, "Not on the invite list.") });
  openToday();
  await screen.findByRole("heading", { name: /not on the invite list/ });
  expect(screen.queryByRole("navigation")).toBeNull();
});

test("keeps the session and offers a retry when the API is down", async () => {
  vi.stubGlobal("fetch", async () => {
    throw new TypeError("Failed to fetch");
  });
  openToday();
  await screen.findByText(/did not answer/);
  expect(supabase.signOut).not.toHaveBeenCalled();
  stubApi({
    "GET /account": () => READY_ACCOUNT,
    "GET /briefs/latest": () => null,
  });
  await press("Try again");
  await screen.findByRole("heading", { name: "Today" });
});

test("a changed time is saved and says when it applies", async () => {
  const calls = stubApi({
    "GET /account": () => READY_ACCOUNT,
    "GET /topics": () => [],
    "PATCH /account": (change: Partial<Settings>) => ({
      ...READY_ACCOUNT,
      ...change,
      next_brief_at: "2027-01-05T18:00:00Z",
    }),
  });
  render(
    <AppLayout>
      <SettingsPage />
    </AppLayout>,
  );
  await userEvent.selectOptions(await screen.findByLabelText("Time"), "18");
  await press("Save times");
  await screen.findByText(/applies from your next brief, Tuesday.*6:00/);
  expect(calls.at(-1)?.body).toEqual({
    brief_frequency: "daily",
    brief_weekday: 1,
    brief_hour: 18,
    time_zone: "UTC",
  });
});

test("adds a source, says it waits for review, and removes it", async () => {
  let sources: Source[] = [];
  const calls = stubApi({
    "GET /account/sources": () => sources,
    "POST /account/sources": ({ address }: { address: string }) => {
      if (address === "bad") return refuse(422, "Give a repository.");
      sources = [
        {
          id: "s1",
          kind: "github_releases",
          name: "owner/name",
          url: "https://github.com/owner/name",
          followed: true,
          status: "in_review",
        },
      ];
    },
    "DELETE /account/sources/s1": () => {
      sources = [];
    },
  });
  render(<Sources />);
  await screen.findByText(/Nothing yet/);
  await userEvent.selectOptions(
    screen.getByLabelText("Kind"),
    "github_releases",
  );
  const address = screen.getByLabelText("Address");
  await userEvent.type(address, "bad");
  await press("Add source");
  await screen.findByText("Give a repository.");
  await userEvent.clear(address);
  await userEvent.type(address, "owner/name");
  await press("Add source");
  await screen.findByText(/Waiting for review/);
  expect(calls.at(-2)?.body).toEqual({
    kind: "github_releases",
    address: "owner/name",
  });

  await press("Remove owner/name");
  await screen.findByText(/Nothing yet/);
});

test("adds a link with a note, and removes it", async () => {
  let links: Link[] = [];
  const calls = stubApi({
    "GET /links": () => links,
    "POST /links": (link: NewLink) => {
      if (link.address === "bad")
        return refuse(422, "This is not a web address.");
      const added = { ...link, id: "l1", address: `https://${link.address}` };
      links = [added];
      return added;
    },
    "DELETE /links/l1": () => {
      links = [];
    },
  });
  render(<Links />);
  await screen.findByText(/None yet/);
  const address = screen.getByLabelText("Link");
  await userEvent.type(address, "bad");
  await userEvent.type(screen.getByLabelText("Title"), "A guide");
  await userEvent.type(screen.getByLabelText(/Note/), "For Monday");
  await press("Add link");
  await screen.findByText("This is not a web address.");
  await userEvent.clear(address);
  await userEvent.type(address, "example.com/guide");
  await press("Add link");

  const link = await screen.findByRole("link", { name: "A guide" });
  expect(link.getAttribute("href")).toBe("https://example.com/guide");
  await screen.findByText("For Monday");
  expect(calls.at(-2)?.body).toEqual({
    address: "example.com/guide",
    title: "A guide",
    note: "For Monday",
  });

  await press("Remove A guide");
  await screen.findByText(/None yet/);
});

test("names the field when the API refuses a project", async () => {
  const project = {
    id: "p1",
    name: "Checker",
    goal: "Mark answers",
    constraints: null,
    environment: null,
    components: [
      { name: "Lark", version: "3" },
      { name: "lark", version: "4" },
    ],
  };
  const calls = stubApi({
    "PUT /projects/p1": () =>
      refuse(422, [
        {
          loc: ["body", "components"],
          msg: "Value error, two components have the same name",
        },
      ]),
  });
  render(
    <ProjectForm project={project} submitLabel="Save" onSaved={vi.fn()} />,
  );
  await press("Save");
  expect((await screen.findByRole("alert")).textContent).toBe(
    "Check the components: two components have the same name.",
  );
  await press("Remove component 2");
  await press("Save");
  expect(calls.at(-1)?.body).toMatchObject({
    components: [{ name: "Lark", version: "3" }],
  });
});
