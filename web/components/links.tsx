"use client";

import { type FormEvent, useState } from "react";

import {
  addLink,
  getLinks,
  type Link,
  type NewLink,
  removeLink,
} from "@/lib/api";
import { useAction, useLoad } from "@/lib/use-load";

import { Field, Submit } from "./form";
import { Show } from "./states";

const EMPTY: NewLink = { address: "", title: "", note: "" };

/** Pages that no source covers, which the person keeps by hand. */
export function Links() {
  const [links, reload] = useLoad(getLinks);
  return (
    <>
      <section aria-labelledby="links">
        <h2 id="links">Links you added</h2>
        <Show state={links} what="your links" retry={reload}>
          {(all) =>
            all.length === 0 ? (
              <p className="quiet">
                None yet. Keep a page here if no source covers it.
              </p>
            ) : (
              <ul className="list">
                {all.map((link) => (
                  <LinkRow key={link.id} link={link} reload={reload} />
                ))}
              </ul>
            )
          }
        </Show>
      </section>
      <AddLink onAdded={reload} />
    </>
  );
}

function LinkRow({
  link,
  reload,
}: {
  link: Link;
  reload: () => Promise<void>;
}) {
  const { busy, error, run } = useAction();
  const remove = () =>
    run(async () => {
      await removeLink(link.id);
      await reload();
    });
  return (
    <li>
      <div className="grow">
        <a href={link.address} target="_blank" rel="noreferrer">
          {link.title}
        </a>
        {link.note && <p className="quiet">{link.note}</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
      <button
        type="button"
        className="button"
        onClick={remove}
        disabled={busy}
        aria-label={`Remove ${link.title}`}
      >
        Remove
      </button>
    </li>
  );
}

function AddLink({ onAdded }: { onAdded: () => Promise<void> }) {
  const { busy, error, run } = useAction();
  const [link, setLink] = useState(EMPTY);
  const [done, setDone] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setDone(null);
    await run(async () => {
      await addLink(link);
      await onAdded();
      setLink(EMPTY);
      setDone("Link added.");
    });
  };

  return (
    <section aria-labelledby="add-link">
      <h2 id="add-link">Add a link</h2>
      <p className="quiet">
        We keep the title, the address and your note. We do not read the page.
      </p>
      <form onSubmit={submit}>
        <Field label="Link">
          {(ids) => (
            <input
              {...ids}
              // Not type="url", which refuses an address without https://.
              type="text"
              inputMode="url"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              required
              maxLength={2000}
              value={link.address}
              onChange={(event) =>
                setLink({ ...link, address: event.target.value })
              }
            />
          )}
        </Field>
        <Field label="Title">
          {(ids) => (
            <input
              {...ids}
              type="text"
              required
              maxLength={300}
              value={link.title}
              onChange={(event) =>
                setLink({ ...link, title: event.target.value })
              }
            />
          )}
        </Field>
        <Field label="Note" optional>
          {(ids) => (
            <textarea
              {...ids}
              rows={3}
              maxLength={2000}
              value={link.note}
              onChange={(event) =>
                setLink({ ...link, note: event.target.value })
              }
            />
          )}
        </Field>
        <Submit label="Add link" busy={busy} error={error} done={done} />
      </form>
    </section>
  );
}
