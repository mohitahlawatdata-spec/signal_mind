import type { NextConfig } from "next";

// Without this check a missing address would only show once the site is live.
if (process.env.RENDER) {
  for (const name of ["NEXT_PUBLIC_API_URL", "NEXT_PUBLIC_AUTH_URL"]) {
    if (!process.env[name]?.startsWith("https://")) {
      throw new Error(`Set ${name} to an https address. See docs/staging.md.`);
    }
  }
  if (!process.env.NEXT_PUBLIC_AUTH_KEY) {
    throw new Error("Set NEXT_PUBLIC_AUTH_KEY. See docs/staging.md.");
  }
}

const config: NextConfig = {
  // Pages are plain files, so there is no web server to run in production.
  output: "export",
  // /sign-in/ is then the file sign-in/index.html, which every static host serves.
  trailingSlash: true,
  // Its usual corner covers the navigation on a phone.
  devIndicators: { position: "top-right" },
};

export default config;
