import Link from "next/link";
import type { ReactNode } from "react";

import { Brand } from "@/components/brand";
import { LegalLinks } from "@/components/legal-links";

/** Around each legal page. Remove the notice only once a lawyer has approved the texts, as in
 * docs/legal.md. */
export default function LegalLayout({ children }: { children: ReactNode }) {
  return (
    <div className="legal">
      <header>
        <Link href="/" aria-label="SignalMind, home">
          <Brand />
        </Link>
      </header>
      <main>
        <p className="note" role="note">
          <strong>Draft.</strong> A lawyer has not checked this page yet. Words
          in [brackets] are still to be filled in.
        </p>
        {children}
      </main>
      <LegalLinks />
    </div>
  );
}
