"use client";

import Link from "next/link";

import { HourStrip } from "@/components/hour-strip";
import { useSession } from "@/components/session";
import { Empty } from "@/components/states";
import { formatMoment } from "@/lib/time";

export default function TodayPage() {
  const { account } = useSession();
  return (
    <>
      <h1>Today</h1>
      {account.next_brief_at && (
        <section className="next" aria-labelledby="next">
          <h2 id="next">Next brief</h2>
          <p className="moment">
            {formatMoment(account.next_brief_at, account.time_zone)}
          </p>
          <HourStrip hour={account.brief_hour} />
          <Link href="/settings">Change the time or topics</Link>
        </section>
      )}
      <Empty title="No briefs yet">
        <p>
          Your briefs will appear here. Until then, a{" "}
          <Link href="/projects">project</Link> helps us say what a change means
          for your work.
        </p>
      </Empty>
    </>
  );
}
