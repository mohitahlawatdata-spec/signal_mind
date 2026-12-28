"use client";

import { useState } from "react";

import { SureButton } from "@/components/form";
import { useSession } from "@/components/session";
import { Empty, Problem, Show } from "@/components/states";
import { decideBrief, getReviews, type HeldBrief } from "@/lib/api";
import { formatMoment } from "@/lib/time";
import { useAction, useLoad } from "@/lib/use-load";

import { Item } from "./item";

export function Review() {
  const { account } = useSession();
  if (!account.reviewer) {
    return (
      <Problem
        title="Only the reviewer can open this"
        message="Your own briefs are under Today."
      />
    );
  }
  return <Briefs />;
}

function Briefs() {
  const [briefs, reload] = useLoad(getReviews);
  return (
    <Show state={briefs} what="the briefs" retry={reload}>
      {(all) => {
        const waiting = all.filter(({ status }) => status === "in_review");
        const approved = all.filter(({ status }) => status === "ready");
        return (
          <>
            {waiting.length === 0 ? (
              <Empty title="Nothing to review">
                <p>
                  Each brief appears here some hours before it is due, and you
                  get an email.
                </p>
              </Empty>
            ) : (
              <p className="lead" role="status">
                {waiting.length === 1
                  ? "1 brief waits for you."
                  : `${waiting.length} briefs wait for you.`}{" "}
                One that you do not approve in time is not sent.
              </p>
            )}
            {waiting.map((brief) => (
              <Waiting key={brief.id} brief={brief} reload={reload} />
            ))}
            {approved.length > 0 && (
              <section aria-labelledby="approved">
                <h2 id="approved">Approved, not sent yet</h2>
                <ul className="list">
                  {approved.map((brief) => (
                    <Approved key={brief.id} brief={brief} reload={reload} />
                  ))}
                </ul>
              </section>
            )}
          </>
        );
      }}
    </Show>
  );
}

type BriefProps = { brief: HeldBrief; reload: () => Promise<void> };

/** The reviewer's own time first, because that is the deadline they have to meet. */
function Due({ brief }: { brief: HeldBrief }) {
  const { account } = useSession();
  const mine = formatMoment(brief.send_at, account.time_zone);
  const theirs = formatMoment(brief.send_at, brief.time_zone);
  return (
    <>
      {mine}
      {mine !== theirs && ` (${theirs} for them)`}
    </>
  );
}

function Waiting({ brief, reload }: BriefProps) {
  const { busy, error, run } = useAction();
  const [editing, setEditing] = useState<string | null>(null);
  const decide = (decision: "approve" | "skip") =>
    run(async () => {
      await decideBrief(brief, decision);
      await reload();
    });
  return (
    <section className="held" aria-labelledby={brief.id}>
      <h2 id={brief.id}>{brief.reader}</h2>
      <p className="quiet">
        {brief.job_role && `${brief.job_role} · `}
        Approve by <Due brief={brief} />
      </p>
      <ol>
        {brief.items.map((item) => (
          <Item
            key={item.id}
            brief={brief}
            item={item}
            editing={editing === item.id}
            setEditing={(on) => setEditing(on ? item.id : null)}
            reload={reload}
          />
        ))}
      </ol>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button
          type="button"
          className="button primary"
          // Approving now would lose what is being typed.
          disabled={busy || editing !== null || brief.items.length === 0}
          aria-label={`Approve: ${brief.reader}`}
          onClick={() => decide("approve")}
        >
          Approve
        </button>
        <SureButton
          label="Do not send"
          ask="Yes, do not send"
          subject={brief.reader}
          disabled={busy}
          onSure={() => decide("skip")}
        />
      </div>
    </section>
  );
}

function Approved({ brief, reload }: BriefProps) {
  const { busy, error, run } = useAction();
  return (
    <li>
      <div className="grow">
        <h3>{brief.reader}</h3>
        <p className="quiet">
          Goes out <Due brief={brief} />
        </p>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
      <button
        type="button"
        className="button"
        disabled={busy}
        aria-label={`Take back: ${brief.reader}`}
        onClick={() =>
          run(async () => {
            await decideBrief(brief, "hold");
            await reload();
          })
        }
      >
        Take back
      </button>
    </li>
  );
}
