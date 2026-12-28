import type { Metadata } from "next";
import { Suspense } from "react";

import { Loading } from "@/components/states";

import { Past } from "./past";

export const metadata: Metadata = { title: "Past briefs" };

export default function PastPage() {
  // The pages are plain files, so what to show is only known in the browser.
  return (
    <Suspense fallback={<Loading what="your past briefs" />}>
      <Past />
    </Suspense>
  );
}
