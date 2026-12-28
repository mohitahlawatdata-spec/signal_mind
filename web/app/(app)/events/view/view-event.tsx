"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback } from "react";

import {
  Kicker,
  Matches,
  Outbound,
  Reactions,
  useReaction,
  useVisit,
} from "@/components/event";
import { useSession } from "@/components/session";
import { Show } from "@/components/states";
import {
  type Claim,
  type Coverage,
  type EventDetails,
  getEvent,
  type Quote,
} from "@/lib/api";
import { formatDate, formatDay } from "@/lib/time";
import { useLoad } from "@/lib/use-load";

/** The event named by `?id=`, with everything behind it. */
export function ViewEvent() {
  const id = useSearchParams().get("id") ?? "";
  return <OneEvent key={id} id={id} />;
}

function OneEvent({ id }: { id: string }) {
  const [state, reload] = useLoad(useCallback(() => getEvent(id), [id]));
  return (
    <Show state={state} what="this change" retry={reload}>
      {(event) => <Details event={event} />}
    </Show>
  );
}

function Details({ event }: { event: EventDetails }) {
  useVisit();
  const { account } = useSession();
  const reaction = useReaction(event, event.brief_item_id);
  return (
    <>
      <p className="back">
        <Link href={`/briefs/view?id=${event.brief_id}`}>
          Brief of {formatDay(event.brief_date)}
        </Link>
      </p>
      <Kicker event={event} />
      <h1>{event.title}</h1>
      <p className="summary">{event.what_changed}</p>
      <dl className="facts">
        <dt>Affects</dt>
        <dd>{event.who_it_affects}</dd>
        <dt>Why picked</dt>
        <dd>{event.reason}</dd>
        <dt>Next step</dt>
        <dd>{event.next_step}</dd>
        <dt>When</dt>
        <dd>{formatDate(event.happened_at, account.time_zone)}</dd>
      </dl>
      <Matches eventId={event.event_id} matches={event.matches} />
      <Reactions title={event.title} reaction={reaction} />

      <section aria-labelledby="claims">
        <h2 id="claims">What the sources say</h2>
        {event.summary_only && (
          <p>
            We could read only a summary, so details in the full text may be
            missing here.
          </p>
        )}
        {!event.summary_only && event.evidence_limits && (
          <p>{event.evidence_limits}</p>
        )}
        {event.claims.length === 0 && (
          <p className="quiet">
            We found no statement that we could back with a quote.
          </p>
        )}
        {event.claims.map((claim, index) => (
          <ClaimEvidence key={index} claim={claim} />
        ))}
      </section>

      <section aria-labelledby="sources">
        <h2 id="sources">Sources</h2>
        <ul className="list">
          {event.sources.map((item, index) => (
            <li key={index}>
              <div className="grow">
                <Outbound url={item.url}>{item.title}</Outbound>
                <p className="quiet">
                  {[
                    item.source,
                    item.attribution !== item.source &&
                      `by ${item.attribution}`,
                    item.published_at &&
                      formatDate(item.published_at, account.time_zone),
                    READ[item.content_level],
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

const READ: Record<Coverage["content_level"], string> = {
  full_text: "read in full",
  summary_only: "only a summary read",
  metadata_only: "only the title read",
};

function ClaimEvidence({ claim }: { claim: Claim }) {
  const against = claim.quotes.filter(({ stance }) => stance !== "supports");
  return (
    <article className="claim">
      <h3>{claim.statement}</h3>
      <p className="labels">
        <span className="label">
          {claim.basis === "independent_evidence"
            ? "Independent evidence"
            : "The maker’s own statement"}
        </span>
        {against.length > 0 && (
          <span className="label disputed">Sources disagree</span>
        )}
      </p>
      {claim.quotes
        .filter(({ stance }) => stance === "supports")
        .map((quote, index) => (
          <Quoted key={index} quote={quote} />
        ))}
      {against.map((quote, index) => (
        <Quoted key={index} quote={quote} />
      ))}
      {claim.uncertainty && (
        <p>
          <strong>Not certain:</strong> {claim.uncertainty}
        </p>
      )}
    </article>
  );
}

function Quoted({ quote }: { quote: Quote }) {
  return (
    <figure>
      <blockquote>“{quote.quote}”</blockquote>
      <figcaption>
        {quote.stance === "contradicts" && <strong>Says otherwise: </strong>}
        <Outbound url={quote.url}>{quote.source}</Outbound>
      </figcaption>
    </figure>
  );
}
