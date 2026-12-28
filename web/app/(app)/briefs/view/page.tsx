import type { Metadata } from "next";
import { Suspense } from "react";

import { Loading } from "@/components/states";

import { ViewBrief } from "./view-brief";

export const metadata: Metadata = { title: "Brief" };

export default function ViewBriefPage() {
  // The pages are plain files, so what to show is only known in the browser.
  return (
    <Suspense fallback={<Loading what="the brief" />}>
      <ViewBrief />
    </Suspense>
  );
}
