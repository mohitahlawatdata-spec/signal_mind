import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

import { address, resetWorld, router, supabase } from "./world";

// Sign-in and navigation are the two things around the pages that tests replace.
vi.mock("@/lib/auth", () => ({
  auth: () => supabase,
  signOut: () => supabase.signOut(),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(address.query),
}));

// jsdom has no page to scroll.
window.scrollTo = () => {};

beforeEach(resetWorld);
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
