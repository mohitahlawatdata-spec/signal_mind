"use client";

import { useSession } from "@/components/session";
import { Problem, Show } from "@/components/states";
import { getWeeks } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

import { Claims } from "./claims";
import { Gates } from "./gates";
import { Weeks } from "./weeks";

export function Quality() {
  const { account } = useSession();
  if (!account.reviewer) {
    return (
      <Problem
        title="Only the reviewer can open this"
        message="Your own briefs are under Today."
      />
    );
  }
  return <Report />;
}

function Report() {
  const [report, reload] = useLoad(getWeeks);
  return (
    <>
      <p className="lead">
        How good the briefs are, in totals for all readers.
      </p>
      <section aria-labelledby="gates">
        <h2 id="gates">Is it good enough?</h2>
        <Show state={report} what="the targets" retry={reload}>
          {({ gates }) => <Gates gates={gates} />}
        </Show>
      </section>
      <section aria-labelledby="weeks">
        <h2 id="weeks">Week by week</h2>
        <Show state={report} what="the weekly report" retry={reload}>
          {({ weeks }) => <Weeks weeks={weeks} />}
        </Show>
      </section>
      <section aria-labelledby="claims">
        <h2 id="claims">Check claims by hand</h2>
        <Claims />
      </section>
    </>
  );
}
