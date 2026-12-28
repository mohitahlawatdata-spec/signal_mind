import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import AppLayout from "@/app/(app)/layout";
import SettingsPage from "@/app/(app)/settings/page";
import LegalLayout from "@/app/(legal)/layout";
import OurSourcesPage from "@/app/(legal)/our-sources/page";
import PrivacyPage from "@/app/(legal)/privacy/page";
import TermsPage from "@/app/(legal)/terms/page";

import { READY_ACCOUNT, refuse, stubApi, supabase } from "./world";

const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));

function openSettings(routes: Parameters<typeof stubApi>[0]) {
  const calls = stubApi({
    "GET /account": () => READY_ACCOUNT,
    "GET /topics": () => [],
    ...routes,
  });
  render(
    <AppLayout>
      <SettingsPage />
    </AppLayout>,
  );
  return calls;
}

test("the export becomes a file", async () => {
  const files: Blob[] = [];
  vi.stubGlobal(
    "URL",
    Object.assign(URL, {
      createObjectURL: (file: Blob) => `blob:${files.push(file)}`,
      revokeObjectURL: () => {},
    }),
  );
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(() => {});
  openSettings({ "GET /account/export": () => ({ tables: { project: [] } }) });
  await press("Export my data");
  await expect.poll(() => click.mock.calls.length).toBe(1);
  expect(JSON.parse(await files[0]!.text())).toEqual({
    tables: { project: [] },
  });
});

test("the account goes only after its address is typed", async () => {
  const calls = openSettings({ "DELETE /account": () => undefined });
  await press("Delete my account");
  const sure = await screen.findByRole("button", { name: "Delete everything" });
  expect(sure).toHaveProperty("disabled", true);
  await userEvent.type(screen.getByLabelText(/to confirm/), "Asha@example.com");
  await userEvent.click(sure);
  await expect.poll(() => supabase.signOut.mock.calls.length).toBe(1);
  expect(calls.at(-1)).toMatchObject({
    route: "DELETE /account",
    body: { email: "Asha@example.com" },
  });
});

test("a refused deletion says why, and stays signed in", async () => {
  openSettings({
    "DELETE /account": () => refuse(409, "Name another reviewer first."),
  });
  await press("Delete my account");
  await userEvent.type(
    await screen.findByLabelText(/to confirm/),
    READY_ACCOUNT.email,
  );
  await press("Delete everything");
  await screen.findByText("Name another reviewer first.");
  expect(supabase.signOut).not.toHaveBeenCalled();
});

test.each([
  ["privacy", PrivacyPage],
  ["terms", TermsPage],
  ["sources", OurSourcesPage],
])("the %s page is a draft, and has the links YouTube requires", (_, Page) => {
  render(
    <LegalLayout>
      <Page />
    </LegalLayout>,
  );
  screen.getByText("Draft.");
  screen.getByText(/YouTube API Services/);
  const links = screen
    .getAllByRole("link")
    .map((link) => link.getAttribute("href"));
  expect(links).toContain("https://www.youtube.com/t/terms");
  if (Page !== TermsPage)
    expect(links).toContain("https://policies.google.com/privacy");
});
