import type { Metadata } from "next";

import { Brand } from "@/components/brand";

import { SignIn } from "./sign-in";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  return (
    <main className="alone">
      <Brand />
      <SignIn />
    </main>
  );
}
