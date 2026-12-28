import { auth } from "./auth";

// The one place that knows where the API is. Next.js replaces this value at build time.
const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type SkillLevel = "beginner" | "intermediate" | "advanced";
export type BriefFrequency = "daily" | "weekly";

export type Settings = {
  job_role: string | null;
  skill_level: SkillLevel;
  minutes_per_brief: number;
  time_zone: string;
  brief_frequency: BriefFrequency;
  brief_hour: number;
  /** 1 is Monday. */
  brief_weekday: number;
  topics: string[];
};

export type Account = Settings & {
  email: string;
  onboarded: boolean;
  /** Empty until onboarding is finished. */
  next_brief_at: string | null;
};

export type Topic = { key: string; name: string; covers: string };

export type SourceKind =
  "feed" | "github_releases" | "arxiv" | "hugging_face" | "youtube";
export type NewSourceKind = "feed" | "github_releases" | "youtube";

export type Source = {
  id: string;
  kind: SourceKind;
  name: string;
  url: string;
  followed: boolean;
  status: "collecting" | "in_review" | "off";
};

export type Component = { name: string; version: string | null };

export type ProjectDetails = {
  name: string;
  goal: string;
  constraints: string | null;
  environment: string | null;
  components: Component[];
};

export type Project = ProjectDetails & { id: string };

/** A failed call. The message can be shown to the person as it is. */
export class ApiError extends Error {
  constructor(
    /** The HTTP status, or 0 when there was no answer. */
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call<T>(
  method: string,
  path: string,
  body?: unknown,
): Promise<T> {
  // This renews an expired session first, if it can.
  const { data, error } = await auth().getSession();
  if (error && error.name === "AuthRetryableFetchError") throw noAnswer();
  if (!data.session) throw new ApiError(401, "Sign in to continue.");

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      cache: "no-store",
      headers: {
        Authorization: `Bearer ${data.session.access_token}`,
        ...(body !== undefined && { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(20_000),
    });
  } catch {
    throw noAnswer();
  }
  if (response.status === 204) return undefined as T;
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, reason(answer));
  return answer as T;
}

function noAnswer(): ApiError {
  return new ApiError(
    0,
    "SignalMind did not answer. Check your connection and try again.",
  );
}

/** FastAPI gives a sentence, or a list with one entry for each bad field. */
function reason(answer: unknown): string {
  const detail = (answer as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const [first] = detail as { loc: (string | number)[]; msg: string }[];
    const field = first?.loc
      .filter((part) => typeof part === "string" && part !== "body")
      .join(" ")
      .replaceAll("_", " ");
    if (first)
      return `Check the ${field}: ${first.msg.replace("Value error, ", "").toLowerCase()}.`;
  }
  return "Something went wrong on our side. Try again in a minute.";
}

export const getTopics = () => call<Topic[]>("GET", "/topics");

export const getAccount = () => call<Account>("GET", "/account");
export const changeAccount = (change: Partial<Settings>) =>
  call<Account>("PATCH", "/account", change);
export const finishOnboarding = () =>
  call<Account>("POST", "/account/finish-onboarding");

export const getSources = () => call<Source[]>("GET", "/account/sources");
export const addSource = (kind: NewSourceKind, address: string) =>
  call<void>("POST", "/account/sources", { kind, address });
export const followSource = (id: string) =>
  call<void>("PUT", `/account/sources/${id}`);
export const unfollowSource = (id: string) =>
  call<void>("DELETE", `/account/sources/${id}`);

export const getProjects = () => call<Project[]>("GET", "/projects");
export const getProject = (id: string) =>
  call<Project>("GET", `/projects/${encodeURIComponent(id)}`);
export const saveProject = (id: string | null, project: ProjectDetails) =>
  id
    ? call<Project>("PUT", `/projects/${encodeURIComponent(id)}`, project)
    : call<Project>("POST", "/projects", project);
export const deleteProject = (id: string) =>
  call<void>("DELETE", `/projects/${encodeURIComponent(id)}`);

export type ChangeType =
  | "release"
  | "update"
  | "deprecation"
  | "security"
  | "pricing"
  | "research"
  | "policy"
  | "other";
export type Rating = "relevant" | "not_relevant" | "skipped";
export type Decision = "seen" | "ignored" | "investigating" | "accepted";
export type MatchStatus = Decision | "new";

/** One item that covers an event. */
export type Coverage = {
  source: string;
  attribution: string;
  title: string;
  /** Empty if the address is not a web page. */
  url: string | null;
  published_at: string | null;
  content_level: "full_text" | "summary_only" | "metadata_only";
};

/** What an event may mean for a project. */
export type Match = {
  id: string;
  project_id: string;
  project: string;
  component: string | null;
  reason: string;
  likely_impact: string;
  uncertainty: string;
  status: MatchStatus;
};

type About = {
  event_id: string;
  change_type: ChangeType;
  topics: string[];
  happened_at: string;
  summary_only: boolean;
  sources: Coverage[];
  disputed_claims: number;
  matches: Match[];
  rating: Rating | null;
  saved: boolean;
};

/** An event as a brief described it. */
export type BriefEntry = About & {
  id: string;
  title: string;
  summary: string;
  reason: string;
  next_step: string;
  evidence_limits: string | null;
  changed_since: boolean;
};

export type Video = {
  id: string;
  title: string;
  channel: string;
  url: string | null;
};

export type Brief = {
  id: string;
  /** Like 2027-01-05. */
  brief_date: string;
  entries: BriefEntry[];
  videos: Video[];
};

export type PastBrief = { id: string; brief_date: string; titles: string[] };

export type Quote = {
  quote: string;
  stance: "supports" | "contradicts";
  source: string;
  title: string;
  url: string | null;
};

export type Claim = {
  statement: string;
  basis: "vendor_statement" | "independent_evidence";
  uncertainty: string | null;
  quotes: Quote[];
};

export type EventDetails = About & {
  title: string;
  what_changed: string;
  who_it_affects: string;
  claims: Claim[];
  brief_id: string;
  brief_item_id: string;
  brief_date: string;
  reason: string;
  next_step: string;
  evidence_limits: string | null;
};

export type FoundEvent = About & {
  title: string;
  what_changed: string;
  brief_id: string;
  brief_date: string;
};

export type Choice = { value: string; name: string };
export type Filters = {
  topics: Choice[];
  sources: Choice[];
  projects: Choice[];
};

export type ProjectMatch = Match & {
  event_id: string;
  title: string;
  found_at: string;
  /** Oldest first. */
  history: { status: MatchStatus; at: string }[];
};

export const getLatestBrief = () => call<Brief | null>("GET", "/briefs/latest");
export const getBrief = (id: string) =>
  call<Brief>("GET", `/briefs/${encodeURIComponent(id)}`);
export const getPastBriefs = (before?: string) =>
  call<{ briefs: PastBrief[]; more: boolean }>(
    "GET",
    before ? `/briefs?before=${before}` : "/briefs",
  );

export const getEvent = (id: string) =>
  call<EventDetails>("GET", `/events/${encodeURIComponent(id)}`);
export const getFilters = () => call<Filters>("GET", "/events/filters");
/** `query` has any of q, topic, source, project, since, until and saved. */
export const searchEvents = (query: string, page: number) =>
  call<{ results: FoundEvent[]; more: boolean }>(
    "GET",
    `/events?${query}&page=${page}`,
  );

/** Tells the API that the event's new project matches have been seen. */
export const markOpened = (eventId: string) =>
  call<void>("POST", `/events/${eventId}/opened`);
export const rateEvent = (
  eventId: string,
  rating: Rating | null,
  briefItemId: string,
) =>
  rating
    ? call<void>("PUT", `/events/${eventId}/rating`, {
        rating,
        brief_item_id: briefItemId,
      })
    : call<void>("DELETE", `/events/${eventId}/rating`);
export const saveEvent = (eventId: string, saved: boolean) =>
  call<void>(saved ? "PUT" : "DELETE", `/events/${eventId}/saved`);

export const getProjectMatches = (projectId: string) =>
  call<ProjectMatch[]>(
    "GET",
    `/projects/${encodeURIComponent(projectId)}/matches`,
  );
export const decideMatch = (matchId: string, status: Decision) =>
  call<void>("PUT", `/recommendations/${matchId}/status`, { status });
