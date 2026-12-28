import type { Metadata } from "next";
import { Suspense } from "react";

import { Loading } from "@/components/states";

import { EditProject } from "./edit-project";

export const metadata: Metadata = { title: "Project" };

export default function EditProjectPage() {
  // The pages are plain files, so the project's ID is only known in the browser.
  return (
    <Suspense fallback={<Loading what="the project" />}>
      <EditProject />
    </Suspense>
  );
}
