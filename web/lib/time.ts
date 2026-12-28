export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

/** "8:00 AM" or "08:00", as this person's browser writes it. */
export function formatHour(hour: number): string {
  return new Date(Date.UTC(2027, 0, 1, hour)).toLocaleTimeString([], {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "UTC",
  });
}

/** Like "Tuesday, January 5 at 8:00 AM", in the time zone that the brief is sent in. */
export function formatMoment(moment: string, timeZone: string): string {
  const date = new Date(moment);
  const day = date.toLocaleDateString([], {
    weekday: "long",
    month: "long",
    day: "numeric",
    timeZone,
  });
  const time = date.toLocaleTimeString([], {
    hour: "numeric",
    minute: "2-digit",
    timeZone,
  });
  // Keep the day and month on one line.
  return `${day.replace(/(?<!,) /g, "\u00a0")} at ${time.replace(" ", "\u00a0")}`;
}

/** A brief's date, given as 2027-01-05, like "Tuesday, January 5". Other years are named. */
export function formatDay(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  const thisYear = date.getUTCFullYear() === new Date().getFullYear();
  return date.toLocaleDateString([], {
    weekday: "long",
    month: "long",
    day: "numeric",
    ...(!thisYear && { year: "numeric" }),
    timeZone: "UTC",
  });
}

/** Like "Jan 5, 2027". */
export function formatDate(moment: string, timeZone: string): string {
  return new Date(moment).toLocaleDateString([], {
    dateStyle: "medium",
    timeZone,
  });
}

/** Today's date in a time zone, as 2027-01-05. */
export function today(timeZone: string): string {
  // Sweden writes dates this way.
  return new Date().toLocaleDateString("sv-SE", { timeZone });
}

// Browsers still use some names that the places themselves have dropped.
const RENAMED: Record<string, string> = {
  "Asia/Calcutta": "Asia/Kolkata",
  "Asia/Katmandu": "Asia/Kathmandu",
  "Asia/Rangoon": "Asia/Yangon",
  "Asia/Saigon": "Asia/Ho_Chi_Minh",
  "Europe/Kiev": "Europe/Kyiv",
};
const current = (zone: string) => RENAMED[zone] ?? zone;

export function browserTimeZone(): string {
  return current(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
}

/** Every zone the browser knows, and the ones given, which it may not list. */
export function timeZones(...include: string[]): string[] {
  const known = Intl.supportedValuesOf("timeZone").map(current);
  return [...new Set([...known, "UTC", ...include])].sort();
}
