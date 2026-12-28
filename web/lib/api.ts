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

/** Briefs are sent only when "ok". The person can undo only "unsubscribed". */
export type EmailStatus = "ok" | "bounced" | "complained" | "unsubscribed";

export type Account = Settings & {
  email: string;
  email_status: EmailStatus;
  /** May look at and approve other people's briefs. */
  reviewer: boolean;
  onboarded: boolean;
  /** Empty until onboarding is finished, and while emails are off. */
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

export type HeldItem = {
  id: string;
  kind: "event" | "video";
  title: string;
  summary: string | null;
  reason: string | null;
  next_step: string | null;
  evidence_limits: string | null;
  match: {
    project: string;
    component: string | null;
    likely_impact: string;
    uncertainty: string;
  } | null;
  sources: { title: string; url: string; attribution: string }[];
  claims: {
    statement: string;
    basis: "vendor_statement" | "independent_evidence";
    uncertainty: string | null;
    quotes: {
      text: string;
      stance: "supports" | "contradicts";
      source: string;
    }[];
  }[];
};

/** Someone's brief that is not sent yet: waiting for approval, or approved ("ready"). */
export type HeldBrief = {
  id: string;
  workspace_id: string;
  reader: string;
  job_role: string | null;
  status: "in_review" | "ready";
  send_at: string;
  time_zone: string;
  items: HeldItem[];
};

export type ItemChange = {
  title: string;
  summary: string;
  reason: string;
  next_step: string;
  evidence_limits: string;
  likely_impact?: string;
  uncertainty?: string;
};

export type Rating = "relevant" | "not_relevant" | "skipped";

/** One claim of a random sample, with the quotes that should support it. */
export type ClaimVerdict = "supported" | "not_supported" | "unsure";

export type SampledClaim = {
  id: string;
  event_title: string;
  statement: string;
  uncertainty: string | null;
  quotes: { quote: string; source: string; title: string; url: string }[];
  verdict: ClaimVerdict | null;
};

export type ClaimSample = {
  name: string;
  made_at: string;
  claims: SampledClaim[];
};

export type Share = { count: number; out_of: number };

export type Week = {
  starts_at: string;
  is_over: boolean;
  readers: number;
  relevant: Share;
  came_back: Share;
  on_time: Share;
  summary_only: Share;
  /** Amounts in US dollars, as decimal text */
  model_cost_usd: string;
  cost_per_reader_usd: string | null;
};

/** One of the five targets that decide whether the pilot is good enough. */
export type Gate = {
  key: "relevance" | "duplicates" | "claims" | "retention" | "on_time";
  target: number;
  /** One result, or one for each of the last two full weeks, newest first. */
  results: Share[];
  state: "met" | "missed" | "not_measured";
  wrong_merges: number | null;
};

export type QualityReport = {
  gates: Gate[];
  /** Newest first. The first is the current week. */
  weeks: Week[];
  claims: {
    name: string;
    size: number;
    checked: number;
    supported: number;
  } | null;
};

/** A page that the person added by hand. */
export type NewLink = { address: string; title: string; note: string };
export type Link = {
  id: string;
  address: string;
  title: string;
  note: string | null;
};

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

  return send(method, path, body, {
    Authorization: `Bearer ${data.session.access_token}`,
  });
}

async function send<T>(
  method: string,
  path: string,
  body: unknown,
  headers: Record<string, string>,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      cache: "no-store",
      headers: {
        ...headers,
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

export const exportAccount = () => call<unknown>("GET", "/account/export");
/** Cannot be undone. The API refuses unless `email` is the account's own address. */
export const deleteAccount = (email: string) =>
  call<void>("DELETE", "/account", { email });

export const switchEmails = (on: boolean) =>
  call<Account>("PUT", "/account/emails", { on });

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

const reviewPath = (brief: HeldBrief) =>
  `/reviews/${brief.workspace_id}/${brief.id}`;
export const getReviews = () => call<HeldBrief[]>("GET", "/reviews");
export const decideBrief = (
  brief: HeldBrief,
  decision: "approve" | "hold" | "skip",
) => call<void>("PUT", reviewPath(brief), { decision });
export const changeItem = (
  brief: HeldBrief,
  itemId: string,
  change: ItemChange,
) => call<void>("PUT", `${reviewPath(brief)}/items/${itemId}`, change);
export const dropItem = (brief: HeldBrief, itemId: string) =>
  call<void>("DELETE", `${reviewPath(brief)}/items/${itemId}`);

export const getWeeks = () => call<QualityReport>("GET", "/quality/weeks");
export const getClaims = () =>
  call<ClaimSample | null>("GET", "/quality/claims");
export const takeSample = () => call<ClaimSample>("POST", "/quality/claims");
export const checkClaim = (id: string, verdict: ClaimVerdict) =>
  call<void>("PUT", `/quality/claims/${id}`, { verdict });

// Links in emails work without signing in: the key in the link says whose email it was.
export const getRatedItem = (key: string, itemId: string) =>
  send<{ title: string; rating: Rating | null }>(
    "POST",
    "/email/item",
    { key, item_id: itemId },
    {},
  );
export const rateFromEmail = (key: string, itemId: string, rating: Rating) =>
  send<void>("POST", "/email/rate", { key, item_id: itemId, rating }, {});
export const switchEmailsFromEmail = (key: string, on: boolean) =>
  send<{ status: EmailStatus }>("POST", "/email/switch", { key, on }, {});
export type ChangeType =
  | "release"
  | "update"
  | "deprecation"
  | "security"
  | "pricing"
  | "research"
  | "policy"
  | "other";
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
/** Notes that they opened something today, and not what. */
export const recordVisit = () => call<void>("PUT", "/visits/today");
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

export const getLinks = () => call<Link[]>("GET", "/links");
export const addLink = (link: NewLink) => call<Link>("POST", "/links", link);
export const removeLink = (id: string) => call<void>("DELETE", `/links/${id}`);
