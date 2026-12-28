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

export const getLinks = () => call<Link[]>("GET", "/links");
export const addLink = (link: NewLink) => call<Link>("POST", "/links", link);
export const removeLink = (id: string) => call<void>("DELETE", `/links/${id}`);
