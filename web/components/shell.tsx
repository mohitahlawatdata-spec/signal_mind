"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";

import { Brand } from "./brand";
import { LegalLinks } from "./legal-links";
import { useSession } from "./session";
import { Loading } from "./states";

const PAGES = [
  { href: "/", label: "Today" },
  { href: "/past", label: "Past" },
  { href: "/projects", label: "Projects" },
  { href: "/sources", label: "Sources" },
  { href: "/settings", label: "Settings" },
];

const FOR_REVIEWER = [
  { href: "/review", label: "Review" },
  { href: "/quality", label: "Quality" },
];

/** Navigation around every page of a person who has finished onboarding. */
export function Shell({ children }: { children: ReactNode }) {
  const { account } = useSession();
  const router = useRouter();
  const path = usePathname();

  useEffect(() => {
    if (!account.onboarded) router.replace("/welcome");
  }, [account.onboarded, router]);

  if (!account.onboarded) {
    return (
      <main className="alone">
        <Loading what="setup" />
      </main>
    );
  }
  return (
    <div className="shell">
      <a className="skip" href="#content">
        Skip to content
      </a>
      <header>
        <Link href="/" aria-label="SignalMind, today">
          <Brand />
        </Link>
      </header>
      <nav aria-label="Main">
        <ul>
          {(account.reviewer ? [...PAGES, ...FOR_REVIEWER] : PAGES).map(
            ({ href, label }) => {
              const inside =
                href === "/" ? path === "/" : path.startsWith(href);
              return (
                <li key={href}>
                  <Link href={href} aria-current={inside ? "page" : undefined}>
                    {label}
                  </Link>
                </li>
              );
            },
          )}
        </ul>
      </nav>
      <main id="content" tabIndex={-1}>
        {children}
        <LegalLinks />
      </main>
    </div>
  );
}
