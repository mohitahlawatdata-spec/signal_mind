import type { Metadata } from "next";

import { Brand } from "@/components/brand";

import { Unsubscribe } from "./unsubscribe";

export const metadata: Metadata = {
  title: "Unsubscribe",
  referrer: "no-referrer",
};

export default function UnsubscribePage() {
  return (
    <main className="alone">
      <Brand />
      <Unsubscribe />
    </main>
  );
}
