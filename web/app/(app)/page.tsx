"use client";

import Link from "next/link";

import { BriefContents, countChanges } from "@/components/brief";
import { HourStrip } from "@/components/hour-strip";
import { useSession } from "@/components/session";
import { Empty, Show } from "@/components/states";
import { getLatestBrief } from "@/lib/api";
import { formatDay, formatMoment, today } from "@/lib/time";
import { useLoad } from "@/lib/use-load";

export default function TodayPage() {
  const { account } = useSession();
  const [latest, reload] = useLoad(getLatestBrief);
  return (
    <Show state={latest} what="your brief" retry={reload}>
      {(brief) =>
        brief ? (
          <>
            <h1>
              {brief.brief_date === today(account.time_zone)
                ? "Today"
                : "Your latest brief"}
            </h1>
            <p className="lead">
              {formatDay(brief.brief_date)} ·{" "}
              {countChanges(brief.entries.length)}
            </p>
            <BriefContents brief={brief} />
            <NextBrief />
          </>
        ) : (
          <>
            <h1>Today</h1>
            <NextBrief />
            <Empty title="No briefs yet">
              <p>
                Your briefs will appear here. Until then, a{" "}
                <Link href="/projects">project</Link> helps us say what a change
                means for your work.
              </p>
            </Empty>
          </>
        )
      }
    </Show>
  );
}

function NextBrief() {
  const { account } = useSession();
  if (!account.next_brief_at) return null;
  return (
    <section className="next" aria-labelledby="next">
      <h2 id="next">Next brief</h2>
      <p className="moment">
        {formatMoment(account.next_brief_at, account.time_zone)}
      </p>
      <HourStrip hour={account.brief_hour} />
      <Link href="/settings">Change the time or topics</Link>
    </section>
  );
}
