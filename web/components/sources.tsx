"use client";

import { type FormEvent, useState } from "react";

import {
  addSource,
  followSource,
  getSources,
  type NewSourceKind,
  type Source,
  type SourceKind,
  unfollowSource,
} from "@/lib/api";
import { useAction, useLoad } from "@/lib/use-load";

import { Field, Submit } from "./form";
import { Show } from "./states";

const KINDS: Record<SourceKind, string> = {
  feed: "Feed",
  github_releases: "GitHub releases",
  arxiv: "arXiv papers",
  hugging_face: "Hugging Face",
  youtube: "YouTube channel",
};

const NEW_KINDS: Record<NewSourceKind, { label: string; example: string }> = {
  feed: { label: "Blog or news feed", example: "example.com/feed.xml" },
  github_releases: { label: "GitHub repository", example: "owner/name" },
  youtube: { label: "YouTube channel", example: "youtube.com/@name" },
};

/** Follow and remove sources, and add one by its address. Every change saves at once. */
export function Sources() {
  const [sources, reload] = useLoad(getSources);
  return (
    <>
      <Show state={sources} what="your sources" retry={reload}>
        {(all) => <SourceList all={all} reload={reload} />}
      </Show>
      <AddSource onAdded={reload} />
    </>
  );
}

function SourceList({
  all,
  reload,
}: {
  all: Source[];
  reload: () => Promise<void>;
}) {
  const followed = all.filter((source) => source.followed);
  const others = all.filter((source) => !source.followed);
  return (
    <>
      <section aria-labelledby="followed">
        <h2 id="followed">You follow</h2>
        {followed.length === 0 ? (
          <p className="quiet">
            Nothing yet. {others.length > 0 && "Follow one below, or "}
            {others.length > 0 ? "add your own." : "Add one below."}
          </p>
        ) : (
          <ul className="list">
            {followed.map((source) => (
              <SourceRow key={source.id} source={source} reload={reload} />
            ))}
          </ul>
        )}
      </section>
      {others.length > 0 && (
        <section aria-labelledby="others">
          <h2 id="others">More to follow</h2>
          <ul className="list">
            {others.map((source) => (
              <SourceRow key={source.id} source={source} reload={reload} />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function SourceRow({
  source,
  reload,
}: {
  source: Source;
  reload: () => Promise<void>;
}) {
  const { busy, error, run } = useAction();
  const change = () =>
    run(async () => {
      await (source.followed ? unfollowSource : followSource)(source.id);
      await reload();
    });
  return (
    <li>
      <div className="grow">
        <a href={source.url} target="_blank" rel="noreferrer">
          {source.name}
        </a>
        <p className="quiet">
          {KINDS[source.kind]}
          {source.status === "in_review" &&
            " · Waiting for review. Collecting starts after we have read its terms."}
          {source.status === "off" && " · Paused by us"}
        </p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
      <button
        type="button"
        className="button"
        onClick={change}
        disabled={busy}
        aria-label={`${source.followed ? "Remove" : "Follow"} ${source.name}`}
      >
        {source.followed ? "Remove" : "Follow"}
      </button>
    </li>
  );
}

function AddSource({ onAdded }: { onAdded: () => Promise<void> }) {
  const { busy, error, run } = useAction();
  const [kind, setKind] = useState<NewSourceKind>("feed");
  const [address, setAddress] = useState("");
  const [done, setDone] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setDone(null);
    await run(async () => {
      await addSource(kind, address);
      await onAdded();
      setAddress("");
      setDone("Added to the sources you follow.");
    });
  };

  return (
    <section aria-labelledby="add">
      <h2 id="add">Add your own</h2>
      <form onSubmit={submit}>
        <Field label="Kind">
          {(ids) => (
            <select
              {...ids}
              value={kind}
              onChange={(event) => setKind(event.target.value as NewSourceKind)}
            >
              {Object.entries(NEW_KINDS).map(([value, { label }]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Address" hint={`Like ${NEW_KINDS[kind].example}`}>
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
              value={address}
              onChange={(event) => setAddress(event.target.value)}
            />
          )}
        </Field>
        <Submit label="Add source" busy={busy} error={error} done={done} />
      </form>
    </section>
  );
}
