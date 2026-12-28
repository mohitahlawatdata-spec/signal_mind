import type { Metadata } from "next";

import { Quality } from "./quality";

export const metadata: Metadata = { title: "Quality" };

export default function QualityPage() {
  return (
    <>
      <h1>Quality</h1>
      <Quality />
    </>
  );
}
