import type { Metadata } from "next";

import { RequireAccount } from "@/components/session";

import { Onboarding } from "./onboarding";

export const metadata: Metadata = { title: "Welcome" };

export default function WelcomePage() {
  return (
    <RequireAccount>
      <Onboarding />
    </RequireAccount>
  );
}
