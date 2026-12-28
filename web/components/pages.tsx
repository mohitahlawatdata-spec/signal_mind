"use client";

import { type ReactNode, useState } from "react";

import { useAction, useLoad } from "@/lib/use-load";

import { Show } from "./states";

type Page<T> = { items: T[]; more: boolean };

/** A list that loads its next page when asked. `load` must not change between renders. */
export function Pages<T>({
  what,
  load,
  empty,
  children,
}: {
  /** Fits after "Loading", like "your past briefs". */
  what: string;
  /** Gets the page's number, from 1, and the last item already shown. */
  load: (page: number, last?: T) => Promise<Page<T>>;
  empty: ReactNode;
  children: (item: T) => ReactNode;
}) {
  const [first, reload] = useLoad(
    // The first page never changes, so neither does this function.
    useState(() => () => load(1))[0],
  );
  const [later, setLater] = useState<(Page<T> & { page: number }) | null>(null);
  const { busy, error, run } = useAction();
  return (
    <Show state={first} what={what} retry={reload}>
      {(page) => {
        const items = [...page.items, ...(later?.items ?? [])];
        const next = () =>
          run(async () => {
            const page = (later?.page ?? 1) + 1;
            const { items: added, more } = await load(page, items.at(-1));
            setLater({
              page,
              items: [...(later?.items ?? []), ...added],
              more,
            });
          });
        if (items.length === 0) return empty;
        return (
          <>
            <ul className="list">{items.map(children)}</ul>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            {(later ?? page).more && (
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={next}
              >
                Show more
              </button>
            )}
          </>
        );
      }}
    </Show>
  );
}
