"use client";

import { type FormEvent, useState } from "react";

import { Field } from "@/components/form";
import { useSession } from "@/components/session";
import { deleteAccount, exportAccount } from "@/lib/api";
import { signOut } from "@/lib/auth";
import { useAction } from "@/lib/use-load";

export function YourData() {
  const exporting = useAction();
  const [deleting, setDeleting] = useState(false);
  return (
    <>
      <p>
        A copy of everything we store about you, as a file that other programs
        can read.
      </p>
      {exporting.error && (
        <p className="error" role="alert">
          {exporting.error}
        </p>
      )}
      <div className="actions">
        <button
          type="button"
          className="button"
          disabled={exporting.busy}
          onClick={() => exporting.run(async () => save(await exportAccount()))}
        >
          {exporting.busy ? "One moment…" : "Export my data"}
        </button>
        {!deleting && (
          <button
            type="button"
            className="button"
            onClick={() => setDeleting(true)}
          >
            Delete my account
          </button>
        )}
      </div>
      {deleting && <DeleteAccount onCancel={() => setDeleting(false)} />}
    </>
  );
}

function DeleteAccount({ onCancel }: { onCancel: () => void }) {
  const { account } = useSession();
  const { busy, error, run } = useAction();
  const [typed, setTyped] = useState("");
  const matches = typed.trim().toLowerCase() === account.email.toLowerCase();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      await deleteAccount(typed);
      await signOut(); // This also leads to the sign-in page.
    });
  };
  return (
    <form onSubmit={submit}>
      <p>
        This deletes your briefs, projects, ratings and settings at once, and
        nobody can bring them back. To return later you need a new invitation.
        Emails we have sent stay in your own inbox.
      </p>
      <Field label={`Type ${account.email} to confirm`}>
        {(ids) => (
          <input
            {...ids}
            type="email"
            autoComplete="off"
            autoFocus
            required
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        )}
      </Field>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button
          type="submit"
          className="button danger"
          disabled={busy || !matches}
        >
          {busy ? "One moment…" : "Delete everything"}
        </button>
        <button type="button" className="button" onClick={onCancel}>
          Keep my account
        </button>
      </div>
    </form>
  );
}

function save(data: unknown) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = `signalmind-${new Date().toISOString().slice(0, 10)}.json`;
  link.click();
  URL.revokeObjectURL(url);
}
