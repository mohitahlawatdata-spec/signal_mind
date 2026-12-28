import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import { Confirm } from "@/app/sign-in/confirm/confirm";
import { SignIn } from "@/app/sign-in/sign-in";

import { router, supabase, tellAuth } from "./world";

const press = (name: string | RegExp) =>
  userEvent.click(screen.getByRole("button", { name }));

async function askForEmail(address: string) {
  await userEvent.type(screen.getByLabelText("Email"), address);
  await press("Email me a link");
}

test("signs in with the code from the email", async () => {
  render(<SignIn />);
  await askForEmail("asha@example.com");
  await screen.findByRole("heading", { name: "Check your email" });
  expect(supabase.signInWithOtp).toHaveBeenCalledWith({
    email: "asha@example.com",
    options: { emailRedirectTo: "http://localhost:3000/sign-in/confirm/" },
  });

  await userEvent.type(screen.getByLabelText("Code"), "123 456");
  await press("Sign in");
  expect(supabase.verifyOtp).toHaveBeenCalledWith({
    email: "asha@example.com",
    token: "123456",
    type: "email",
  });
  act(() => tellAuth("SIGNED_IN"));
  expect(router.replace).toHaveBeenCalledWith("/");
});

test("refuses someone who is not invited", async () => {
  supabase.signInWithOtp.mockResolvedValue({
    error: { status: 403, message: "This address is not on the invite list." },
  });
  render(<SignIn />);
  await askForEmail("stranger@example.com");
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toMatch("not on the invite list");
  expect(screen.getByLabelText("Email")).toBeTruthy();
});

test("still asks for the code after a phone reloads the page", async () => {
  const first = render(<SignIn />);
  await askForEmail("asha@example.com");
  await screen.findByRole("heading", { name: "Check your email" });
  first.unmount();

  render(<SignIn />);
  await screen.findByText("asha@example.com");
  await press("Use a different address");
  expect(screen.getByLabelText("Email")).toBeTruthy();
});

test("uses the link only when the person presses the button", async () => {
  window.location.hash = "token_hash=abc";
  render(<Confirm />);
  await screen.findByRole("button", { name: /Sign in/ });
  expect(supabase.verifyOtp).not.toHaveBeenCalled();
  await press(/Sign in/);
  expect(supabase.verifyOtp).toHaveBeenCalledWith({
    token_hash: "abc",
    type: "email",
  });
  expect(router.replace).toHaveBeenCalledWith("/");
});

test("offers a new link when the old one is used up", async () => {
  supabase.verifyOtp.mockResolvedValue({ error: { name: "AuthApiError" } });
  window.location.hash = "token_hash=abc";
  render(<Confirm />);
  await screen.findByRole("button", { name: /Sign in/ });
  await press(/Sign in/);
  await screen.findByText("This link no longer works");
  expect(router.replace).not.toHaveBeenCalled();
});

test("accepts Supabase's standard link, which arrives signed in", async () => {
  render(<Confirm />);
  await expect.poll(() => router.replace.mock.calls).toEqual([["/"]]);
});
