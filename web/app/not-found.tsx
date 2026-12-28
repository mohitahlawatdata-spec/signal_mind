import Link from "next/link";

import { Brand } from "@/components/brand";

export default function NotFound() {
  return (
    <main className="alone">
      <Brand />
      <h1>There is no page here</h1>
      <p className="lead">
        The address may be mistyped, or the page has moved.
      </p>
      <Link className="button primary" href="/">
        Go to today
      </Link>
    </main>
  );
}
