import { GoTrueClient } from "@supabase/auth-js";

// Supabase Auth's address and publishable key. Both are built into the pages; neither is
// secret. The local sign-in server needs no key.
const AUTH_URL = process.env.NEXT_PUBLIC_AUTH_URL ?? "http://localhost:9999";
const AUTH_KEY = process.env.NEXT_PUBLIC_AUTH_KEY;

let client: GoTrueClient | undefined;

/** The one sign-in client. It keeps the session in this browser and renews it. */
export function auth(): GoTrueClient {
  client ??= new GoTrueClient({
    url: AUTH_URL,
    headers: AUTH_KEY ? { apikey: AUTH_KEY } : {},
    storageKey: "signalmind.session",
    // People often open the email on another device or in the mail app's own browser. The
    // other flow ("pkce") only works in the browser that asked for the link.
    flowType: "implicit",
    detectSessionInUrl: true,
  });
  return client;
}

/** Ends the session here. Other devices stay signed in. */
export async function signOut(): Promise<void> {
  await auth().signOut({ scope: "local" });
}
