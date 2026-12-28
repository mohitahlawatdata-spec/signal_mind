"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Loading, Problem } from "@/components/states";
import { auth } from "@/lib/auth";
import { useAction } from "@/lib/use-load";

type State =
  { step: "checking" } | { step: "ready"; tokenHash: string } | { step: "bad" };

/**
 * Where the link in the email leads. Our own email puts a one-time token after the `#`,
 * which browsers never send to a server. Supabase's standard email, which a project must use
 * until it has its own email sender, arrives here already signed in.
 */
export function Confirm() {
  const router = useRouter();
  const [state, setState] = useState<State>({ step: "checking" });
  const { busy, error, run } = useAction();

  useEffect(() => {
    let current = true;
    const tokenHash = new URLSearchParams(window.location.hash.slice(1)).get(
      "token_hash",
    );
    const next: Promise<State | null> = tokenHash
      ? Promise.resolve({ step: "ready", tokenHash })
      : auth()
          .getSession()
          .then(({ data }) => (data.session ? null : { step: "bad" }));
    void next.then((found) => {
      if (!current) return;
      if (found) setState(found);
      else router.replace("/");
    });
    return () => {
      current = false;
    };
  }, [router]);

  if (state.step === "checking") return <Loading what="your account" />;
  if (state.step === "bad" || error) {
    return (
      <Problem
        title="This link no longer works"
        message={
          error ??
          "Each link works once, for an hour, and only the newest one counts."
        }
      >
        <Link className="button primary" href="/sign-in">
          Get a new link
        </Link>
      </Problem>
    );
  }
  const confirm = () =>
    run(async () => {
      const { error } = await auth().verifyOtp({
        token_hash: state.tokenHash,
        type: "email",
      });
      if (error?.name === "AuthRetryableFetchError")
        throw new Error("Sign-in did not answer. Open the link again.");
      if (error) setState({ step: "bad" });
      else router.replace("/");
    });
  return (
    <>
      <h1>Finish signing in</h1>
      {/* Mail scanners open links too. A button keeps them from using this one up. */}
      <p className="lead">You asked for this link by email.</p>
      <button
        type="button"
        className="button primary"
        disabled={busy}
        onClick={confirm}
      >
        Sign in to SignalMind
      </button>
    </>
  );
}
