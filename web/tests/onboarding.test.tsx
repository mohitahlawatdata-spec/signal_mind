import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import WelcomePage from "@/app/welcome/page";
import type { Account, Settings } from "@/lib/api";

import { NEW_ACCOUNT, router, stubApi } from "./world";

/** An API that remembers what it is told. */
function rememberingApi(start: Account) {
  let account = start;
  return stubApi({
    "GET /account": () => account,
    "PATCH /account": (change: Partial<Settings>) =>
      (account = { ...account, ...change }),
    "POST /account/finish-onboarding": () =>
      (account = {
        ...account,
        onboarded: true,
        next_brief_at: "2027-01-05T08:00:00Z",
      }),
    "GET /topics": () => [
      { key: "models", name: "New models", covers: "Releases" },
      { key: "agents", name: "Agents", covers: "Tools" },
    ],
    "GET /account/sources": () => [],
    "GET /projects": () => [],
    "POST /projects": (project: object) => ({ id: "p1", ...project }),
  });
}

const press = (name: string) =>
  userEvent.click(screen.getByRole("button", { name }));

test("goes through every step and saves each one", async () => {
  const calls = rememberingApi(NEW_ACCOUNT);
  render(<WelcomePage />);

  await userEvent.type(await screen.findByLabelText("Your role"), "Engineer");
  await userEvent.click(screen.getByLabelText(/Build with it/));
  await press("Continue");

  await screen.findByRole("heading", { name: /keep up with/ });
  await screen.findByLabelText(/New models/);
  await press("Continue");
  expect(screen.getByRole("alert").textContent).toMatch("at least one topic");
  await userEvent.click(screen.getByLabelText(/New models/));
  await press("Continue");

  await screen.findByRole("heading", { name: /Where should we look/ });
  await press("Continue");

  await screen.findByRole("heading", { name: /When should/ });
  await userEvent.click(screen.getByLabelText("Once a week"));
  await userEvent.selectOptions(screen.getByLabelText("Day"), "Friday");
  await press("Continue");

  await userEvent.type(await screen.findByLabelText("Name"), "Checker");
  await userEvent.type(screen.getByLabelText("Goal"), "Mark answers");
  await userEvent.type(screen.getByLabelText("Component 1"), "PostgreSQL");
  await press("Save and finish");

  await expect.poll(() => router.replace.mock.calls).toContainEqual(["/"]);
  const changes = calls.filter(({ route }) => !route.startsWith("GET"));
  expect(changes.map(({ route }) => route)).toEqual([
    "PATCH /account",
    "PATCH /account",
    "PATCH /account",
    "POST /projects",
    "POST /account/finish-onboarding",
  ]);
  expect(changes[0]?.body).toEqual({
    job_role: "Engineer",
    skill_level: "advanced",
    minutes_per_brief: 10,
  });
  expect(changes[1]?.body).toEqual({ topics: ["models"] });
  expect(changes[2]?.body).toMatchObject({
    brief_frequency: "weekly",
    brief_weekday: 5,
  });
  expect(changes[3]?.body).toMatchObject({
    components: [{ name: "PostgreSQL", version: "" }],
  });
  expect(new Set(calls.map(({ token }) => token))).toEqual(
    new Set(["Bearer the-token"]),
  );
});

test("never skips an answer that a brief needs", async () => {
  rememberingApi({ ...NEW_ACCOUNT, job_role: "Engineer" });
  window.location.hash = "project";
  render(<WelcomePage />);
  await screen.findByRole("heading", { name: /keep up with/ });
});

test("the browser's Back button goes back one step", async () => {
  rememberingApi({ ...NEW_ACCOUNT, job_role: "Engineer", topics: ["models"] });
  window.location.hash = "schedule";
  render(<WelcomePage />);
  await screen.findByRole("heading", { name: /When should/ });
  act(() => {
    window.location.hash = "topics";
  });
  const heading = await screen.findByRole("heading", { name: /keep up with/ });
  expect(document.activeElement).toBe(heading);
});
