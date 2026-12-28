"use client";

import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";

import {
  type ChangeType,
  type Coverage,
  type Decision,
  decideMatch,
  markOpened,
  recordVisit,
  type Match,
  type MatchStatus,
  rateEvent,
  type Rating,
  saveEvent,
} from "@/lib/api";
import { useAction } from "@/lib/use-load";

const CHANGE_TYPES: Record<ChangeType, string> = {
  release: "Release",
  update: "Update",
  deprecation: "Being retired",
  security: "Security",
  pricing: "Pricing",
  research: "Research",
  policy: "Rules",
  other: "News",
};

/** The kind of change and its topics, above a title. */
export function Kicker({
  event,
}: {
  event: { change_type: ChangeType; topics: string[] };
}) {
  return (
    <p className="quiet">
      {[CHANGE_TYPES[event.change_type], ...event.topics].join(" · ")}
    </p>
  );
}

/** A link out, or only its words when the address is not a web page. */
export function Outbound({
  url,
  children,
}: {
  url: string | null;
  children: ReactNode;
}) {
  if (!url) return <span>{children}</span>;
  return (
    <a href={url} target="_blank" rel="noreferrer">
      {children}
    </a>
  );
}

/** Each source by name, linked to what it published. */
export function SourceNames({ sources }: { sources: Coverage[] }) {
  return (
    <ul className="names">
      {sources.map((item, index) => (
        <li key={index}>
          <Outbound url={item.url}>{item.source}</Outbound>
        </li>
      ))}
    </ul>
  );
}

const RATINGS: { value: Rating; label: string }[] = [
  { value: "relevant", label: "Relevant" },
  { value: "not_relevant", label: "Not relevant" },
  { value: "skipped", label: "Skip" },
];

/** What this person did with an event. Every change saves at once. */
export function useReaction(
  event: { event_id: string; rating: Rating | null; saved: boolean },
  briefItemId: string,
) {
  const [rating, setRating] = useState(event.rating);
  const [saved, setSaved] = useState(event.saved);
  const { busy, error, run } = useAction();
  return {
    rating,
    saved,
    busy,
    error,
    rate: (next: Rating | null) =>
      run(async () => {
        await rateEvent(event.event_id, next, briefItemId);
        setRating(next);
      }),
    save: (next: boolean) =>
      run(async () => {
        await saveEvent(event.event_id, next);
        setSaved(next);
      }),
  };
}

export function Reactions({
  title,
  reaction,
  children,
}: {
  title: string;
  reaction: ReturnType<typeof useReaction>;
  /** More buttons, before "Save". */
  children?: ReactNode;
}) {
  const { rating, saved, busy, error, rate, save } = reaction;
  return (
    <div className="reactions">
      <div className="actions">
        {children}
        <button
          type="button"
          className="button"
          aria-pressed={saved}
          aria-label={`Save ${title}`}
          disabled={busy}
          onClick={() => save(!saved)}
        >
          {saved ? "Saved" : "Save"}
        </button>
      </div>
      <div className="ratings" role="group" aria-label={`Rate ${title}`}>
        {RATINGS.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            className="button"
            aria-pressed={rating === value}
            disabled={busy}
            // Pressing the chosen one again takes it back.
            onClick={() => rate(rating === value ? null : value)}
          >
            {label}
          </button>
        ))}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export const STATUSES: Record<MatchStatus, string> = {
  new: "New",
  seen: "Seen",
  investigating: "Investigating",
  accepted: "Accepted",
  ignored: "Ignored",
};

const DECISIONS: { value: Decision; label: string }[] = [
  { value: "seen", label: "Not decided" },
  { value: "investigating", label: "Investigating" },
  { value: "accepted", label: "Accepted" },
  { value: "ignored", label: "Ignored" },
];

/** What to do about a project match. Saves as soon as it changes. */
export function DecisionSelect({
  match,
  about,
  onDecided,
}: {
  match: { id: string; status: MatchStatus };
  /** What the decision is about, for screen readers. */
  about: string;
  onDecided?: () => void;
}) {
  const [status, setStatus] = useState(match.status);
  const { busy, error, run } = useAction();
  const decide = (next: Decision) =>
    run(async () => {
      await decideMatch(match.id, next);
      setStatus(next);
      onDecided?.();
    });
  return (
    <div className="decision">
      <label>
        <span>Your decision</span>
        <select
          aria-label={`Your decision on ${about}`}
          value={status === "new" ? "seen" : status}
          disabled={busy}
          onChange={(event) => decide(event.target.value as Decision)}
        >
          {DECISIONS.map(({ value, label }) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

/** For a page that shows a brief or an event. Whether people come back is one of our targets. */
export function useVisit() {
  useEffect(() => {
    recordVisit().catch(() => {}); // Not worth a message
  }, []);
}

/** What an event may mean for each of this person's projects. */
export function Matches({
  eventId,
  matches,
}: {
  eventId: string;
  matches: Match[];
}) {
  const unseen = matches.some((match) => match.status === "new");
  useEffect(() => {
    // Only a note that it was seen, so a failure is not worth a message.
    if (unseen) markOpened(eventId).catch(() => {});
  }, [eventId, unseen]);

  return matches.map((match) => (
    <div key={match.id} className="match">
      <h3>
        <svg viewBox="0 0 14 16" width="14" height="16" aria-hidden="true">
          <rect x="0" y="9" width="3" height="6" />
          <rect x="5" y="0" width="3" height="15" className="peak" />
          <rect x="10" y="8" width="3" height="7" />
        </svg>
        <span>
          Affects{" "}
          <Link href={`/projects/view?id=${match.project_id}`}>
            {match.project}
          </Link>
          {match.component && ` (${match.component})`}
        </span>
      </h3>
      <p>{match.likely_impact}</p>
      <p>
        <strong>Not certain:</strong> {match.uncertainty}
      </p>
      <DecisionSelect match={match} about={match.project} />
    </div>
  ));
}
