import type { ReactNode } from "react";

import type { Loaded } from "@/lib/use-load";

export function Loading({ what }: { what: string }) {
  return (
    <p className="loading" role="status">
      Loading {what}…
    </p>
  );
}

/** Something that did not work, and what to do about it. */
export function Problem({
  title,
  message,
  children,
}: {
  title: string;
  message: string;
  children?: ReactNode;
}) {
  return (
    <div className="problem" role="alert">
      <h2>{title}</h2>
      <p>{message}</p>
      {children}
    </div>
  );
}

/** A place with nothing in it yet, and how to fill it. */
export function Empty({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="empty">
      <h2>{title}</h2>
      {children}
    </div>
  );
}

/** Shows what was loaded, or that it is loading, or why it failed with a way to retry. */
export function Show<T>({
  state,
  what,
  retry,
  children,
}: {
  state: Loaded<T>;
  /** Fits after "Loading" and "We could not load", like "your projects". */
  what: string;
  retry: () => void;
  children: (data: T) => ReactNode;
}) {
  if (state.status === "loading") return <Loading what={what} />;
  if (state.status === "failed") {
    return (
      <Problem title={`We could not load ${what}`} message={state.message}>
        <button type="button" className="button" onClick={retry}>
          Try again
        </button>
      </Problem>
    );
  }
  return children(state.data);
}
