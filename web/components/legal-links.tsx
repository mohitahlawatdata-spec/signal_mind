import Link from "next/link";

/** The pages that everyone must be able to find, signed in or not. */
export function LegalLinks() {
  return (
    <footer className="legal-links">
      <Link href="/privacy">Privacy</Link>
      <Link href="/terms">Terms</Link>
      <Link href="/our-sources">Where the news comes from</Link>
    </footer>
  );
}
