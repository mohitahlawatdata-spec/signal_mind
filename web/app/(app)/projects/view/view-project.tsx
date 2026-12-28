"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback } from "react";

import { DecisionSelect, STATUSES } from "@/components/event";
import { useSession } from "@/components/session";
import { Empty, Show } from "@/components/states";
import { getProject, getProjectMatches, type ProjectMatch } from "@/lib/api";
import { formatDate } from "@/lib/time";
import { useLoad } from "@/lib/use-load";

/** The project named by `?id=`, and the changes that may matter to it. */
export function ViewProject() {
  const id = useSearchParams().get("id") ?? "";
  return <OneProject key={id} id={id} />;
}

function OneProject({ id }: { id: string }) {
  const [state, reload] = useLoad(
    useCallback(
      () => Promise.all([getProject(id), getProjectMatches(id)]),
      [id],
    ),
  );
  return (
    <>
      <p className="back">
        <Link href="/projects">Projects</Link>
      </p>
      <Show state={state} what="this project" retry={reload}>
        {([project, matches]) => {
          const decided = matches.filter(isDecided);
          const open = matches.filter((match) => !isDecided(match));
          return (
            <>
              <h1>{project.name}</h1>
              <p className="lead">{project.goal}</p>
              <p className="quiet">
                {project.components
                  .map(({ name, version }) =>
                    version ? `${name} ${version}` : name,
                  )
                  .join(" · ") || "No components listed"}
              </p>
              <div className="actions apart">
                <Link className="button" href={`/projects/edit?id=${id}`}>
                  Change project
                </Link>
              </div>
              {matches.length === 0 && (
                <Empty title="No matches yet">
                  <p>
                    When a brief has a change that may affect this project, it
                    is listed here with what you decided.
                  </p>
                </Empty>
              )}
              <MatchList title="To decide" matches={open} onDecided={reload} />
              <MatchList title="Decided" matches={decided} onDecided={reload} />
            </>
          );
        }}
      </Show>
    </>
  );
}

const isDecided = ({ status }: ProjectMatch) =>
  status === "accepted" || status === "ignored";

function MatchList({
  title,
  matches,
  onDecided,
}: {
  title: string;
  matches: ProjectMatch[];
  onDecided: () => void;
}) {
  const { account } = useSession();
  const day = (moment: string) => formatDate(moment, account.time_zone);
  if (matches.length === 0) return null;
  return (
    <section aria-label={title}>
      <h2>{title}</h2>
      {matches.map((match) => (
        <article key={match.id} className="claim">
          <h3>
            <Link href={`/events/view?id=${match.event_id}`}>
              {match.title}
            </Link>
          </h3>
          <dl className="facts">
            {match.component && (
              <>
                <dt>Part</dt>
                <dd>{match.component}</dd>
              </>
            )}
            <dt>Why</dt>
            <dd>{match.reason}</dd>
            <dt>Impact</dt>
            <dd>{match.likely_impact}</dd>
            <dt>Not certain</dt>
            <dd>{match.uncertainty}</dd>
            <dt>History</dt>
            <dd>
              <ol className="history">
                <li>Found {day(match.found_at)}</li>
                {match.history.map(({ status, at }, index) => (
                  <li key={index}>
                    {STATUSES[status]} {day(at)}
                  </li>
                ))}
              </ol>
            </dd>
          </dl>
          <DecisionSelect
            match={match}
            about={match.title}
            onDecided={onDecided}
          />
        </article>
      ))}
    </section>
  );
}
