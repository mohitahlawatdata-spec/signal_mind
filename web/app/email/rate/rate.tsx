"use client";

import { useCallback, useState } from "react";

import { Loading, Problem, Show } from "@/components/states";
import { getRatedItem, rateFromEmail, type Rating } from "@/lib/api";
import { useLinkValues } from "@/lib/link-values";
import { useAction, useLoad } from "@/lib/use-load";

const CHOICES: { value: Rating; label: string }[] = [
  { value: "relevant", label: "Relevant" },
  { value: "not_relevant", label: "Not relevant" },
];

export function Rate() {
  const link = useLinkValues();
  if (!link) return <Loading what="the story" />;
  const [key, item] = [link.get("key"), link.get("item")];
  if (!key || !item) {
    return (
      <Problem
        title="This link is not complete"
        message="Open it from the email again."
      />
    );
  }
  return (
    <RateItem
      key={item}
      linkKey={key}
      item={item}
      chosen={link.get("rating")}
    />
  );
}

function RateItem({
  linkKey,
  item,
  chosen,
}: {
  linkKey: string;
  item: string;
  chosen: string | null;
}) {
  const load = useCallback(() => getRatedItem(linkKey, item), [linkKey, item]);
  const [story, reload] = useLoad(load);
  const { busy, error, run } = useAction();
  const [saved, setSaved] = useState<Rating | null>(null);

  return (
    <Show state={story} what="the story" retry={reload}>
      {({ title, rating }) => {
        const current = saved ?? rating;
        return (
          <>
            <h1>Was this relevant to you?</h1>
            <p className="lead">{title}</p>
            {/* Mail scanners open links too. A button keeps them from rating. */}
            <div className="actions">
              {CHOICES.map(({ value, label }) => (
                <button
                  key={value}
                  type="button"
                  className={
                    value === (current ?? chosen) ? "button primary" : "button"
                  }
                  aria-pressed={value === current}
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await rateFromEmail(linkKey, item, value);
                      setSaved(value);
                    })
                  }
                >
                  {label}
                </button>
              ))}
            </div>
            <p className="answer" role="status">
              {!error &&
                (current
                  ? `Saved as ${current === "relevant" ? "relevant" : "not relevant"}. You can still change it.`
                  : "Press one to save it.")}
            </p>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
          </>
        );
      }}
    </Show>
  );
}
