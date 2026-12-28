import type { Share, Week } from "@/lib/api";

const MOST_WEEKS = 4;

type Measure = {
  name: string;
  about: string;
  share?: (week: Week) => Share;
  text?: (week: Week) => string;
};

const MEASURES: Measure[] = [
  {
    name: "Relevant",
    about: "Items rated relevant. Target 80%, once 100 are rated.",
    share: (week) => week.relevant,
  },
  {
    name: "Came back",
    about:
      "People who opened or rated something the week before, and again. Target 50%. Reading only the email does not count.",
    share: (week) => week.came_back,
  },
  {
    name: "On time",
    about: "Briefs sent within 30 minutes. Target 95%.",
    share: (week) => week.on_time,
  },
  {
    name: "Summary only",
    about: "News where we could not read the full text.",
    share: (week) => week.summary_only,
  },
  {
    name: "Readers",
    about: "People who were sent a brief.",
    text: (week) => String(week.readers),
  },
  {
    name: "Cost per reader",
    about: "Everything spent on models, shared out.",
    text: (week) => dollars(week.cost_per_reader_usd),
  },
  {
    name: "Cost in all",
    about: "Everything spent on models.",
    text: (week) => dollars(week.model_cost_usd),
  },
];

export function Weeks({ weeks }: { weeks: Week[] }) {
  return (
    // Focusable, so that a keyboard can scroll it on a narrow screen
    <div className="wide" role="region" aria-labelledby="weeks" tabIndex={0}>
      <table>
        <thead>
          <tr>
            <td />
            {weeks.slice(0, MOST_WEEKS).map((week) => (
              <th key={week.starts_at} scope="col">
                {formatDay(week.starts_at)}
                {!week.is_over && <small>so far</small>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {MEASURES.map(({ name, about, share, text }) => (
            <tr key={name}>
              <th scope="row">
                {name}
                <small>{about}</small>
              </th>
              {weeks.slice(0, MOST_WEEKS).map((week) => (
                <td key={week.starts_at}>
                  {share ? <Part share={share(week)} /> : text?.(week)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The counts stay beside the share, since 100% of two ratings means little. */
function Part({ share: { count, out_of } }: { share: Share }) {
  if (out_of === 0) return <small>None yet</small>;
  return (
    <>
      {percent({ count, out_of })}
      <small>
        {count} of {out_of}
      </small>
    </>
  );
}

/** Rounded down, so that nothing looks like it met a target that it just missed. */
export const percent = ({ count, out_of }: Share) =>
  `${Math.floor((100 * count) / out_of)}%`;

const dollars = (amount: string | null) =>
  amount === null ? "–" : `$${Number(amount).toFixed(2)}`;

/** Weeks are counted in UTC, so their first day is shown in it too. */
const formatDay = (moment: string) =>
  new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  }).format(new Date(moment));
