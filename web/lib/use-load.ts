"use client";

import { useCallback, useEffect, useState } from "react";

export type Loaded<T> =
  | { status: "loading" }
  | { status: "failed"; message: string }
  | { status: "ready"; data: T };

/** Loads something when the page opens. `load` must not change between renders. */
export function useLoad<T>(
  load: () => Promise<T>,
): [Loaded<T>, () => Promise<void>] {
  const [state, setState] = useState<Loaded<T>>({ status: "loading" });

  // Keeps showing what is there while it loads again.
  const reload = useCallback(async () => {
    try {
      const data = await load();
      setState({ status: "ready", data });
    } catch (error) {
      setState({ status: "failed", message: messageOf(error) });
    }
  }, [load]);

  useEffect(() => {
    let current = true;
    load().then(
      (data) => {
        if (current) setState({ status: "ready", data });
      },
      (error: unknown) => {
        if (current) setState({ status: "failed", message: messageOf(error) });
      },
    );
    return () => {
      current = false;
    };
  }, [load]);

  return [state, reload];
}

/** Runs something the person asked for, such as saving, and keeps its state. */
export function useAction(): {
  busy: boolean;
  error: string | null;
  /** True if the work succeeded. */
  run: (work: () => Promise<void>) => Promise<boolean>;
} {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
      return true;
    } catch (failure) {
      setError(messageOf(failure));
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run };
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
