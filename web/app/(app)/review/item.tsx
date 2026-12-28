"use client";

import { type FormEvent, useState } from "react";

import { Field, Submit, SureButton } from "@/components/form";
import {
  changeItem,
  dropItem,
  type HeldBrief,
  type HeldItem,
  type ItemChange,
} from "@/lib/api";
import { useAction } from "@/lib/use-load";

type Props = {
  brief: HeldBrief;
  item: HeldItem;
  editing: boolean;
  setEditing: (on: boolean) => void;
  reload: () => Promise<void>;
};

/** One story as its reader will get it, with what it rests on. */
export function Item({ brief, item, editing, setEditing, reload }: Props) {
  const { busy, error, run } = useAction();
  if (editing) {
    return (
      <li>
        <EditItem
          brief={brief}
          item={item}
          reload={reload}
          close={() => setEditing(false)}
        />
      </li>
    );
  }
  const { match } = item;
  const notes: [string, string | null | undefined][] = [
    ["Why them", item.reason],
    [
      match
        ? `For ${match.project}${match.component ? ` (${match.component})` : ""}`
        : "",
      match?.likely_impact,
    ],
    ["Not certain", match?.uncertainty],
    ["Next step", item.next_step],
    ["Evidence", item.evidence_limits],
  ];
  return (
    <li>
      <h3>{item.title}</h3>
      {item.summary && <p>{item.summary}</p>}
      <dl>
        {notes.map(
          ([label, text]) =>
            text && (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{text}</dd>
              </div>
            ),
        )}
        <div>
          <dt>{item.kind === "video" ? "Video" : "Sources"}</dt>
          <dd>
            {item.sources.length === 0 && "None. Consider dropping this."}
            {item.sources.map((source) => (
              <a
                key={source.url}
                href={source.url}
                target="_blank"
                rel="noreferrer"
              >
                {source.attribution}: {source.title}
              </a>
            ))}
          </dd>
        </div>
      </dl>
      {item.claims.length > 0 && <Claims claims={item.claims} />}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        {item.kind === "event" && (
          <button
            type="button"
            className="button"
            disabled={busy}
            aria-label={`Edit: ${item.title}`}
            onClick={() => setEditing(true)}
          >
            Edit
          </button>
        )}
        <SureButton
          label="Drop"
          ask="Yes, drop it"
          subject={item.title}
          disabled={busy}
          onSure={() =>
            void run(async () => {
              await dropItem(brief, item.id);
              await reload();
            })
          }
        />
      </div>
    </li>
  );
}

function Claims({ claims }: { claims: HeldItem["claims"] }) {
  const disputed = claims.some(({ quotes }) =>
    quotes.some(({ stance }) => stance === "contradicts"),
  );
  return (
    <details>
      <summary>
        {claims.length === 1 ? "1 claim" : `${claims.length} claims`} with
        quotes
        {disputed && ", and sources disagree"}
      </summary>
      <ul>
        {claims.map((claim) => (
          <li key={claim.statement}>
            <p>
              {claim.statement}{" "}
              <span className="quiet">
                {claim.basis === "vendor_statement"
                  ? "Stated by the source itself."
                  : "Independent evidence."}{" "}
                {claim.uncertainty}
              </span>
            </p>
            {claim.quotes.map((quote) => (
              <blockquote key={quote.source + quote.text}>
                “{quote.text}”{" "}
                <cite>
                  {quote.source}
                  {quote.stance === "contradicts" && ", against"}
                </cite>
              </blockquote>
            ))}
          </li>
        ))}
      </ul>
    </details>
  );
}

function EditItem({
  brief,
  item,
  reload,
  close,
}: Pick<Props, "brief" | "item" | "reload"> & { close: () => void }) {
  const { busy, error, run } = useAction();
  const [text, setText] = useState<ItemChange>({
    title: item.title,
    summary: item.summary ?? "",
    reason: item.reason ?? "",
    next_step: item.next_step ?? "",
    evidence_limits: item.evidence_limits ?? "",
    ...(item.match && {
      likely_impact: item.match.likely_impact,
      uncertainty: item.match.uncertainty,
    }),
  });
  const fields: [keyof ItemChange, string, number][] = [
    ["title", "Title", 2],
    ["summary", "What changed", 3],
    ["reason", "Why them", 2],
    ...(item.match
      ? ([
          ["likely_impact", `Effect on ${item.match.project}`, 2],
          ["uncertainty", "Not certain", 2],
        ] satisfies [keyof ItemChange, string, number][])
      : []),
    ["next_step", "Next step", 2],
    ["evidence_limits", "Evidence", 2],
  ];
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      await changeItem(brief, item.id, text);
      await reload();
      close();
    });
  };
  return (
    <form onSubmit={submit}>
      {fields.map(([name, label, rows]) => (
        <Field key={name} label={label} optional={name === "evidence_limits"}>
          {(ids) => (
            <textarea
              {...ids}
              rows={rows}
              maxLength={2000}
              required={name !== "evidence_limits"}
              value={text[name] ?? ""}
              onChange={(event) =>
                setText({ ...text, [name]: event.target.value })
              }
            />
          )}
        </Field>
      ))}
      <Submit label="Save" busy={busy} error={error}>
        <button type="button" className="button" onClick={close}>
          Cancel
        </button>
      </Submit>
    </form>
  );
}
