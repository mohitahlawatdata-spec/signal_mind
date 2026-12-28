import type { Metadata } from "next";
import { Suspense } from "react";

import { Loading } from "@/components/states";

import { ViewEvent } from "./view-event";

export const metadata: Metadata = { title: "Change" };

export default function ViewEventPage() {
  // The pages are plain files, so what to show is only known in the browser.
  return (
    <Suspense fallback={<Loading what="the evidence" />}>
      <ViewEvent />
    </Suspense>
  );
}
