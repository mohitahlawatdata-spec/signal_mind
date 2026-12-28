"use client";

import { switchEmails } from "@/lib/api";
import { useAction } from "@/lib/use-load";

import { useSession } from "./session";

/** Stops the brief emails, or starts them again. */
export function EmailSwitch() {
  const { account, setAccount } = useSession();
  const { busy, error, run } = useAction();
  const status = account.email_status;
  if (status === "bounced" || status === "complained") {
    return (
      <p>
        We stopped sending to {account.email}, because{" "}
        {status === "bounced"
          ? "our email could not be delivered there"
          : "our email was marked as spam there"}
        . To get briefs again, sign in with another address.
      </p>
    );
  }
  const on = status === "ok";
  return (
    <>
      <p role="status">
        {on
          ? `Your briefs go to ${account.email}.`
          : "Emails are off, so no briefs are made for you."}
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button
        type="button"
        className="button"
        disabled={busy}
        onClick={() => run(async () => setAccount(await switchEmails(!on)))}
      >
        {on ? "Stop the emails" : "Start the emails again"}
      </button>
    </>
  );
}
