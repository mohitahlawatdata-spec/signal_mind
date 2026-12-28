import type { Metadata } from "next";

import { Brand } from "@/components/brand";
import { LegalLinks } from "@/components/legal-links";

import { SignIn } from "./sign-in";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  return (
    <main className="alone">
      <Brand />
      <SignIn />
      <LegalLinks />
    </main>
  );
}
