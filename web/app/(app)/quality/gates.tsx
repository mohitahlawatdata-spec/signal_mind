import type { Gate } from "@/lib/api";

import { percent } from "./weeks";

const ABOUT: Record<Gate["key"], { name: string; how: string }> = {
  relevance: {
    name: "Relevant news",
    how: "Of the items that readers rated, those rated relevant. Over two full weeks, with at least 100 ratings.",
  },
  duplicates: {
    name: "Repeats merged",
    how: "Of the repeated reports in our labelled set, those joined into one story. From the last real run of make quality.",
  },
  claims: {
    name: "Claims backed by a source",
    how: "Of 100 claims picked at random, those that a person found supported by their quotes. All 100 must be checked.",
  },
  retention: {
    name: "Readers who come back",
    how: "Of the people who opened or rated something in one week, those who did in the next. In each of two full weeks.",
  },
  on_time: {
    name: "Briefs on time",
    how: "Sent within 30 minutes of the chosen time. In each of two full weeks.",
  },
};

const STATES: Record<Gate["state"], string> = {
  met: "Met",
  missed: "Missed",
  not_measured: "Not measured yet",
};

/** The five targets that decide whether the pilot is good enough, and where each one stands. */
export function Gates({ gates }: { gates: Gate[] }) {
  const met = gates.filter(({ state }) => state === "met").length;
  return (
    <>
      <p>
        {met === gates.length
          ? "All five targets are met."
          : `${met} of ${gates.length} targets are met.`}{" "}
        The pilot is good enough once all of them hold for two weeks.
      </p>
      <ul className="list">
        {gates.map(({ key, target, results, state, wrong_merges }) => (
          <li key={key}>
            <div className="grow">
              <h3>{ABOUT[key].name}</h3>
              <p className="quiet">{ABOUT[key].how}</p>
              <p>
                Target {Math.round(target * 100)}%.{" "}
                {results.length > 0
                  ? `Now ${results
                      .map(
                        (share) =>
                          `${percent(share)} (${share.count} of ${share.out_of})`,
                      )
                      .join(", and the week before ")}.`
                  : "No results."}
                {wrong_merges !== null &&
                  ` Merged by mistake: ${wrong_merges}.`}
              </p>
            </div>
            <span className={state === "missed" ? "label disputed" : "label"}>
              {STATES[state]}
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}
