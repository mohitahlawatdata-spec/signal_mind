"use client";

import { useRouter } from "next/navigation";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

import { type Account, ApiError, getAccount } from "@/lib/api";
import { auth, signOut } from "@/lib/auth";

import { Loading, Problem } from "./states";

type Session = {
  account: Account;
  /** Call this with the answer to every change, so that all pages show it. */
  setAccount: (account: Account) => void;
};

const SessionContext = createContext<Session | null>(null);

/** The signed-in person. Only for pages inside `RequireAccount`. */
export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs RequireAccount around it");
  return session;
}

/** Shows its content only to a signed-in, invited person. Others go to sign in. */
export function RequireAccount({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [account, setAccount] = useState<Account | null>(null);
  const [failure, setFailure] = useState<ApiError | null>(null);

  const load = useCallback(() => {
    getAccount().then(
      (loaded) => {
        setFailure(null);
        setAccount(loaded);
      },
      async (error: unknown) => {
        if (error instanceof ApiError && error.status === 401) {
          // Clear a session that the API no longer accepts, or sign-in would lead back here.
          await signOut();
          router.replace("/sign-in");
        } else {
          setFailure(
            error instanceof ApiError
              ? error
              : new ApiError(0, "Something went wrong."),
          );
        }
      },
    );
  }, [router]);

  useEffect(load, [load]);

  useEffect(() => {
    // Also hears about signing out in another tab.
    const { data } = auth().onAuthStateChange((event) => {
      if (event === "SIGNED_OUT") router.replace("/sign-in");
    });
    return () => data.subscription.unsubscribe();
  }, [router]);

  if (failure?.status === 403) {
    return (
      <main className="alone">
        <Problem title="You are not on the invite list" message={NOT_INVITED}>
          <button type="button" className="button" onClick={signOut}>
            Use a different address
          </button>
        </Problem>
      </main>
    );
  }
  if (failure) {
    return (
      <main className="alone">
        <Problem
          title="We could not open your account"
          message={failure.message}
        >
          <button type="button" className="button" onClick={load}>
            Try again
          </button>
        </Problem>
      </main>
    );
  }
  if (!account) {
    return (
      <main className="alone">
        <Loading what="your account" />
      </main>
    );
  }
  return (
    <SessionContext value={{ account, setAccount }}>{children}</SessionContext>
  );
}

const NOT_INVITED =
  "SignalMind is open to invited people only for now. If you were invited, sign in with the address the invitation went to.";
