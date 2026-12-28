import type { NextConfig } from "next";

// Without this check a missing address would only show once the site is live.
if (
  process.env.RENDER &&
  !process.env.NEXT_PUBLIC_API_URL?.startsWith("https://")
) {
  throw new Error(
    "Set NEXT_PUBLIC_API_URL to the https address of the API. See docs/staging.md.",
  );
}

const config: NextConfig = {
  // Pages are plain files, so there is no web server to run in production.
  output: "export",
};

export default config;
