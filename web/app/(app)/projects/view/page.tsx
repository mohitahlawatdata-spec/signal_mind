import type { Metadata } from "next";
import { Suspense } from "react";

import { Loading } from "@/components/states";

import { ViewProject } from "./view-project";

export const metadata: Metadata = { title: "Project" };

export default function ViewProjectPage() {
  // The pages are plain files, so what to show is only known in the browser.
  return (
    <Suspense fallback={<Loading what="the project" />}>
      <ViewProject />
    </Suspense>
  );
}
