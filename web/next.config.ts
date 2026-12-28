import type { NextConfig } from "next";

const config: NextConfig = {
  // Pages are plain files, so there is no web server to run in production.
  output: "export",
};

export default config;
