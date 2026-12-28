import type { Metadata } from "next";

import { Brand } from "@/components/brand";

import { Rate } from "./rate";

export const metadata: Metadata = {
  title: "Rate a story",
  referrer: "no-referrer",
};

export default function RatePage() {
  return (
    <main className="alone">
      <Brand />
      <Rate />
    </main>
  );
}
