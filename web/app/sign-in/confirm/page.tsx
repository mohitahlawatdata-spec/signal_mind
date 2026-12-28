import type { Metadata } from "next";

import { Brand } from "@/components/brand";

import { Confirm } from "./confirm";

export const metadata: Metadata = {
  title: "Sign in",
  referrer: "no-referrer",
};

export default function ConfirmPage() {
  return (
    <main className="alone">
      <Brand />
      <Confirm />
    </main>
  );
}
