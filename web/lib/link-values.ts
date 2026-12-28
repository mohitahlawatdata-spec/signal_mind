"use client";

import { useSyncExternalStore } from "react";

const subscribe = (changed: () => void) => {
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
};

/**
 * What a link in an email carries after its `#`, which browsers never send to a server.
 * Null while the page is starting.
 */
export function useLinkValues(): URLSearchParams | null {
  const hash = useSyncExternalStore(
    subscribe,
    () => window.location.hash,
    () => null,
  );
  return hash === null ? null : new URLSearchParams(hash.slice(1));
}
