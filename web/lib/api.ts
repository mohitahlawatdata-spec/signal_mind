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

export type QualityReport = {
  /** Newest first. The first is the current week. */
  weeks: Week[];
  claims: {
    name: string;
    size: number;
    checked: number;
    supported: number;
  } | null;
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
