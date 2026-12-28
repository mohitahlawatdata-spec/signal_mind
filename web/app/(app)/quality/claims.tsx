"use client";

import { useRef, useState } from "react";

import { SureButton } from "@/components/form";
import { Empty, Show } from "@/components/states";
import {
  checkClaim,
  type ClaimSample,
  type ClaimVerdict,
  getClaims,
  takeSample,
} from "@/lib/api";
import { useAction, useLoad } from "@/lib/use-load";

import { percent } from "./weeks";

const VERDICTS: { verdict: ClaimVerdict; label: string }[] = [
  { verdict: "supported", label: "Yes" },
  { verdict: "not_supported", label: "No" },
  { verdict: "unsure", label: "Not sure" },
];

export function Claims() {
  const [sample, reload] = useLoad(getClaims);
  const { busy, error, run } = useAction();
  const take = () =>
    run(async () => {
      await takeSample();
      await reload();
    });
  return (
    <>
      <Show state={sample} what="the claims" retry={reload}>
        {(found) =>
          found ? (
            // A new sample starts from its own first claim.
            <Checking key={found.name} sample={found} />
          ) : (
            <Empty title="No sample yet">
              <p>
                Take 100 claims at random from the news that readers can see,
                and say whether each one&rsquo;s quotes support it.
              </p>
            </Empty>
          )
        }
      </Show>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {sample.status === "ready" && (
        <div className="actions">
          {sample.data ? (
            <SureButton
              label="Take a new sample"
              ask="Yes, replace this one"
              subject="claims"
              disabled={busy}
              onSure={take}
            />
          ) : (
            <button
              type="button"
              className="button primary"
              disabled={busy}
              onClick={take}
            >
              Take a sample
            </button>
          )}
        </div>
      )}
    </>
  );
}

function Checking({ sample }: { sample: ClaimSample }) {
  const [claims, setClaims] = useState(sample.claims);
  const firstOpen = claims.findIndex(({ verdict }) => verdict === null);
  const [at, setAt] = useState(firstOpen === -1 ? 0 : firstOpen);
  const heading = useRef<HTMLHeadingElement>(null);
  const { busy, error, run } = useAction();

  const checked = claims.filter(({ verdict }) => verdict !== null).length;
  const supported = claims.filter(
    ({ verdict }) => verdict === "supported",
  ).length;
  const claim = claims[at];
  if (!claim) return null;

  const go = (to: number) => {
    setAt(to);
    // The buttons stay where they are, so tell a screen reader what is new.
    heading.current?.focus();
  };
  const say = (verdict: ClaimVerdict) =>
    run(async () => {
      await checkClaim(claim.id, verdict);
      setClaims(
        claims.map((one) => (one.id === claim.id ? { ...one, verdict } : one)),
      );
      if (at < claims.length - 1) go(at + 1);
    });

  return (
    <>
      <p className="quiet">
        {sample.name}. {checked} of {claims.length} checked
        {checked > 0 &&
          `, ${percent({ count: supported, out_of: checked })} of them supported`}
        . The target is 95%, and &ldquo;not sure&rdquo; counts as no.
      </p>
      <article className="claim" aria-labelledby="claim">
        <p className="quiet">
          Claim {at + 1} of {claims.length} · {claim.event_title}
        </p>
        <h3 id="claim" ref={heading} tabIndex={-1}>
          {claim.statement}
        </h3>
        {claim.uncertainty && <p className="quiet">{claim.uncertainty}</p>}
        <ul>
          {claim.quotes.map(({ quote, source, title, url }) => (
            <li key={`${url} ${quote}`}>
              <blockquote>{quote}</blockquote>
              <a href={url} target="_blank" rel="noreferrer">
                {title}
              </a>{" "}
              <small>{source}</small>
            </li>
          ))}
        </ul>
        <fieldset disabled={busy}>
          <legend>Do the quotes support the claim?</legend>
          <div className="actions">
            {VERDICTS.map(({ verdict, label }) => (
              <button
                key={verdict}
                type="button"
                className="button"
                aria-pressed={claim.verdict === verdict}
                onClick={() => say(verdict)}
              >
                {label}
              </button>
            ))}
          </div>
        </fieldset>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="actions">
          <button
            type="button"
            className="button"
            disabled={at === 0}
            onClick={() => go(at - 1)}
          >
            Previous
          </button>
          <button
            type="button"
            className="button"
            disabled={at === claims.length - 1}
            onClick={() => go(at + 1)}
          >
            Next
          </button>
        </div>
      </article>
    </>
  );
}
