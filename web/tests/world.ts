import { vi } from "vitest";

import type { Account } from "@/lib/api";

export const router = { push: vi.fn(), replace: vi.fn() };

/** The part of the page's address after "?". Set it before rendering. */
export const address = { query: "" };

const SESSION = { access_token: "the-token" };
type Listener = (event: string, session: typeof SESSION | null) => void;
const listeners = new Set<Listener>();

/** A stand-in for the Supabase Auth client. */
export const supabase = {
  getSession: vi.fn(),
  signInWithOtp: vi.fn(),
  verifyOtp: vi.fn(),
  signOut: vi.fn(),
  onAuthStateChange(listener: Listener) {
    listeners.add(listener);
    return {
      data: { subscription: { unsubscribe: () => listeners.delete(listener) } },
    };
  },
};

export function tellAuth(event: "SIGNED_IN" | "SIGNED_OUT") {
  const session = event === "SIGNED_IN" ? SESSION : null;
  listeners.forEach((listener) => listener(event, session));
}

export function resetWorld() {
  vi.clearAllMocks();
  listeners.clear();
  sessionStorage.clear();
  window.location.hash = "";
  address.query = "";
  supabase.getSession.mockResolvedValue({ data: { session: SESSION } });
  supabase.signInWithOtp.mockResolvedValue({ error: null });
  supabase.verifyOtp.mockResolvedValue({ error: null });
  supabase.signOut.mockResolvedValue({ error: null });
}

export const NEW_ACCOUNT: Account = {
  email: "asha@example.com",
  email_status: "ok",
  reviewer: false,
  onboarded: false,
  job_role: null,
  skill_level: "intermediate",
  minutes_per_brief: 10,
  time_zone: "UTC",
  brief_frequency: "daily",
  brief_hour: 8,
  brief_weekday: 1,
  topics: [],
  next_brief_at: null,
};

export const READY_ACCOUNT: Account = {
  ...NEW_ACCOUNT,
  onboarded: true,
  job_role: "AI engineer",
  topics: ["models"],
  next_brief_at: "2027-01-05T08:00:00Z",
};

export type Call = {
  route: string;
  query: string;
  body: unknown;
  token: string | null;
};

/** Answers the API's routes, given as "GET /account". Returns every call it gets. */
export function stubApi(
  routes: Record<string, (body: never) => unknown>,
): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const { pathname, search } = new URL(url);
    const route = `${init.method} ${pathname}`;
    const body: unknown = init.body && JSON.parse(init.body as string);
    const token = new Headers(init.headers).get("Authorization");
    calls.push({ route, query: search, body, token });
    const answer = routes[route];
    if (!answer) throw new Error(`the test has no answer for ${route}`);
    const result = answer(body as never);
    if (result instanceof Response) return result;
    return result === undefined
      ? new Response(null, { status: 204 })
      : Response.json(result);
  });
  return calls;
}

export const refuse = (status: number, detail: unknown) =>
  Response.json({ detail }, { status });
