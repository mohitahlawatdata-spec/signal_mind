"use client";

import Link from "next/link";
import { useState } from "react";

import type { Brief, BriefEntry, Video } from "@/lib/api";

import {
  Kicker,
  Matches,
  Outbound,
  Reactions,
  SourceNames,
  useReaction,
  useVisit,
} from "./event";

export const countChanges = (count: number) =>
  count === 0
    ? "Nothing important enough"
    : `${count} ${count === 1 ? "change" : "changes"}`;

/** Everything in one brief: the changes in order, then the videos. */
export function BriefContents({ brief }: { brief: Brief }) {
  useVisit();
  return (
    <>
      {brief.entries.map((entry) => (
        <Entry key={entry.id} entry={entry} />
      ))}
      {brief.videos.length > 0 && <Videos videos={brief.videos} />}
    </>
  );
}

function Entry({ entry }: { entry: BriefEntry }) {
  const reaction = useReaction(entry, entry.id);
  // Whether the button that had the focus has just gone.
  const [folded, setFolded] = useState(false);
  const page = `/events/view?id=${entry.event_id}`;

  if (reaction.rating === "skipped") {
    return (
      <article className="entry skipped">
        <h2>
          <Link href={page}>{entry.title}</Link>
        </h2>
        <button
          type="button"
          className="button"
          aria-label={`Undo skipping ${entry.title}`}
          autoFocus={folded}
          disabled={reaction.busy}
          onClick={() => reaction.rate(null)}
        >
          Undo skip
        </button>
        {reaction.error && (
          <p className="error" role="alert">
            {reaction.error}
          </p>
        )}
      </article>
    );
  }
  const limits =
    entry.evidence_limits ??
    (entry.summary_only ? "We could read only a summary of this." : null);
  return (
    <article className="entry">
      <Kicker event={entry} />
      <h2>
        <Link href={page}>{entry.title}</Link>
      </h2>
      {entry.changed_since && (
        <p className="note">
          This has changed since the brief. <Link href={page}>See it now</Link>
        </p>
      )}
      <p className="summary">{entry.summary}</p>
      <dl className="facts">
        <dt>Why picked</dt>
        <dd>{entry.reason}</dd>
        <dt>Next step</dt>
        <dd>{entry.next_step}</dd>
        <dt>Sources</dt>
        <dd>
          <SourceNames sources={entry.sources} />
          {entry.disputed_claims > 0 && (
            <p>
              They disagree on{" "}
              {entry.disputed_claims === 1
                ? "one point"
                : `${entry.disputed_claims} points`}
              .
            </p>
          )}
        </dd>
        {limits && (
          <>
            <dt>Limits</dt>
            <dd>{limits}</dd>
          </>
        )}
      </dl>
      <Matches eventId={entry.event_id} matches={entry.matches} />
      <Reactions
        title={entry.title}
        reaction={{
          ...reaction,
          rate: (next) => {
            setFolded(next === "skipped");
            return reaction.rate(next);
          },
        }}
      >
        <Link className="button" href={page}>
          See the evidence
        </Link>
      </Reactions>
    </article>
  );
}

function Videos({ videos }: { videos: Video[] }) {
  return (
    <section aria-labelledby="videos">
      <h2 id="videos">New videos</h2>
      <p className="quiet">
        From YouTube channels you follow, in no special order. We have not
        watched or checked them.
      </p>
      <ul className="list">
        {videos.map((video) => (
          <li key={video.id}>
            <div className="grow">
              <Outbound url={video.url}>{video.title}</Outbound>
              <p className="quiet">{video.channel}</p>
            </div>
          </li>
        ))}
      </ul>
      <p className="quiet">
        <Outbound url="https://www.youtube.com/t/terms">
          YouTube’s Terms of Service
        </Outbound>{" "}
        ·{" "}
        <Outbound url="https://policies.google.com/privacy">
          Google’s privacy policy
        </Outbound>
      </p>
    </section>
  );
}
