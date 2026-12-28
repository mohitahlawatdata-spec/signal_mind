import type { NextConfig } from "next";

const config: NextConfig = {
  // Pages are plain files, so there is no web server to run in production.
  output: "export",
  // /sign-in/ is then the file sign-in/index.html, which every static host serves.
  trailingSlash: true,
  // Its usual corner covers the navigation on a phone.
  devIndicators: { position: "top-right" },
};

export default config;
