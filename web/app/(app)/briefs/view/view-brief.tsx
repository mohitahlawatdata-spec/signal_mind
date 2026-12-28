"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback } from "react";

import { BriefContents, countChanges } from "@/components/brief";
import { Show } from "@/components/states";
import { getBrief } from "@/lib/api";
import { formatDay } from "@/lib/time";
import { useLoad } from "@/lib/use-load";

/** The brief named by `?id=`. */
export function ViewBrief() {
  const id = useSearchParams().get("id") ?? "";
  return <OneBrief key={id} id={id} />;
}

function OneBrief({ id }: { id: string }) {
  const [state, reload] = useLoad(useCallback(() => getBrief(id), [id]));
  return (
    <>
      <p className="back">
        <Link href="/past">Past briefs</Link>
      </p>
      <Show state={state} what="this brief" retry={reload}>
        {(brief) => (
          <>
            <h1>{formatDay(brief.brief_date)}</h1>
            <p className="lead">{countChanges(brief.entries.length)}</p>
            <BriefContents brief={brief} />
          </>
        )}
      </Show>
    </>
  );
}
