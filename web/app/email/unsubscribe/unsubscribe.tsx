"use client";

import { useState } from "react";

import { Loading, Problem } from "@/components/states";
import { switchEmailsFromEmail } from "@/lib/api";
import { useLinkValues } from "@/lib/link-values";
import { useAction } from "@/lib/use-load";

export function Unsubscribe() {
  const link = useLinkValues();
  const { busy, error, run } = useAction();
  // Null until they press something. Opening the page changes nothing.
  const [on, setOn] = useState<boolean | null>(null);

  if (!link) return <Loading what="the page" />;
  const key = link.get("key");
  if (!key) {
    return (
      <Problem
        title="This link is not complete"
        message="Open it from the email again."
      />
    );
  }
  const change = (next: boolean) =>
    run(async () => {
      const { status } = await switchEmailsFromEmail(key, next);
      if (next && status !== "ok")
        throw new Error("Your address refused our email, so it stays off.");
      setOn(next);
    });
  return (
    <>
      <h1>
        {on === null
          ? "Stop the brief emails?"
          : on
            ? "Your briefs are on again"
            : "You are unsubscribed"}
      </h1>
      <p className="lead" role="status">
        {on === null
          ? "Your account and past ratings stay."
          : on
            ? "The next one comes at your usual time."
            : "We will not send you another brief."}
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button
        type="button"
        className={on === null ? "button primary" : "button"}
        disabled={busy}
        onClick={() => change(on === false)}
      >
        {on === false ? "Start them again" : "Unsubscribe"}
      </button>
    </>
  );
}
