"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  type FormEvent,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import { Field, Submit } from "@/components/form";
import { auth } from "@/lib/auth";
import { useAction } from "@/lib/use-load";

// Phones often reload this page while the person is in their mail app. This brings them back
// to the code field.
const SENT_TO = "signalmind.sent-to";

export function SignIn() {
  const router = useRouter();
  const stored = useSyncExternalStore(
    () => () => {},
    () => sessionStorage.getItem(SENT_TO),
    () => null,
  );
  const [chosen, setChosen] = useState<string | null | undefined>();
  const sentTo = chosen === undefined ? stored : chosen;

  const setSentTo = (email: string | null) => {
    if (email) sessionStorage.setItem(SENT_TO, email);
    else sessionStorage.removeItem(SENT_TO);
    setChosen(email);
  };

  useEffect(() => {
    // Signed in already, by the code, or by opening the link in another tab.
    const { data } = auth().onAuthStateChange((_event, session) => {
      if (!session) return;
      sessionStorage.removeItem(SENT_TO);
      router.replace("/");
    });
    return () => data.subscription.unsubscribe();
  }, [router]);

  return sentTo ? (
    <EnterCode email={sentTo} onStartAgain={() => setSentTo(null)} />
  ) : (
    <EnterEmail onSent={setSentTo} />
  );
}

async function sendEmail(email: string): Promise<void> {
  const { error } = await auth().signInWithOtp({
    email,
    options: { emailRedirectTo: `${window.location.origin}/sign-in/confirm/` },
  });
  if (error) throw new Error(explain(error));
}

function explain(error: { code?: string; status?: number; message: string }) {
  if (error.status === 429)
    return "Too many emails were asked for. Wait a minute, then try again.";
  if (
    error.code === "email_address_invalid" ||
    error.code === "validation_failed"
  )
    return "Check the email address.";
  if (error.code === "otp_expired")
    return "That code is wrong or too old. Check it, or ask for a new email.";
  if (/invite list/.test(error.message))
    return "This address is not on the invite list. SignalMind is open to invited people only for now.";
  return "Sign-in is not working right now. Try again in a minute.";
}

function EnterEmail({ onSent }: { onSent: (email: string) => void }) {
  const { busy, error, run } = useAction();
  const [email, setEmail] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const address = email.trim();
      await sendEmail(address);
      onSent(address);
    });
  };
  return (
    <>
      <h1>Sign in</h1>
      <p className="lead">
        A short brief of what changed in AI, with sources, matched to what you
        are building.
      </p>
      <form onSubmit={submit}>
        <Field label="Email" hint="We send you a link. There is no password.">
          {(ids) => (
            <input
              {...ids}
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          )}
        </Field>
        <p className="quiet">
          By signing in you accept our <Link href="/terms">terms</Link> and{" "}
          <Link href="/privacy">privacy page</Link>.
        </p>
        <Submit label="Email me a link" busy={busy} error={error} />
      </form>
    </>
  );
}

function EnterCode({
  email,
  onStartAgain,
}: {
  email: string;
  onStartAgain: () => void;
}) {
  const checking = useAction();
  const sending = useAction();
  const [code, setCode] = useState("");
  const [sentAgain, setSentAgain] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void checking.run(async () => {
      const { error } = await auth().verifyOtp({
        email,
        token: code.replace(/\s/g, ""),
        type: "email",
      });
      if (error) throw new Error(explain(error));
    });
  };
  const resend = async () => {
    setSentAgain(false);
    setSentAgain(await sending.run(() => sendEmail(email)));
  };

  return (
    <>
      <h1 ref={heading} tabIndex={-1}>
        Check your email
      </h1>
      <p className="lead">
        We sent a link to <strong>{email}</strong>. Open it on any device, or
        type the code from the email here.
      </p>
      <form onSubmit={submit}>
        <Field label="Code">
          {(ids) => (
            <input
              {...ids}
              className="code"
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              required
              pattern="[0-9\s]{6,12}"
              title="The number in the email"
              value={code}
              onChange={(event) => setCode(event.target.value)}
            />
          )}
        </Field>
        <Submit label="Sign in" busy={checking.busy} error={checking.error} />
      </form>
      <p className="quiet">
        Nothing there after a minute? Check your spam folder.
      </p>
      <div className="actions">
        <button
          type="button"
          className="button"
          disabled={sending.busy}
          onClick={resend}
        >
          Send it again
        </button>
        <button type="button" className="button" onClick={onStartAgain}>
          Use a different address
        </button>
      </div>
      {sending.error && (
        <p className="error" role="alert">
          {sending.error}
        </p>
      )}
      <p className="done" role="status">
        {sentAgain && "Sent. Only the newest email works."}
      </p>
    </>
  );
}
