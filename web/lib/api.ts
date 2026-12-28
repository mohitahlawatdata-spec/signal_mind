// The one place that knows where the API is. Next.js replaces this value at build time.
const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Health = {
  status: "ok" | "error";
  database: "ok" | "unreachable";
  worker: "ok" | "stopped" | "unknown";
  version: string | null;
};

/** Throws when the API cannot be reached or does not answer with JSON. */
export async function getHealth(): Promise<Health> {
  // A 503 still carries a health report, so the status code is not checked here.
  const response = await fetch(`${API_URL}/health`, {
    cache: "no-store",
    signal: AbortSignal.timeout(10_000),
  });
  return (await response.json()) as Health;
}
