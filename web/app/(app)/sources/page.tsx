import type { Metadata } from "next";

import { Links } from "@/components/links";
import { Sources } from "@/components/sources";

export const metadata: Metadata = { title: "Sources" };

export default function SourcesPage() {
  return (
    <>
      <h1>Sources</h1>
      <p className="lead">Where your briefs come from.</p>
      <Sources />
      <Links />
    </>
  );
}
