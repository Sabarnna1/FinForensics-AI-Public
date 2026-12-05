import type { NextConfig } from "next";

const config: NextConfig = {
  distDir: process.env.FINFORENSICS_E2E_DIST || ".next",
  typescript: { tsconfigPath: process.env.FINFORENSICS_E2E_TSCONFIG || "tsconfig.json" },
  output: process.env.FINFORENSICS_STATIC === "1" ? "export" : undefined,
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || "",
  devIndicators: false,
  agentRules: false,
  poweredByHeader: false,
};

export default config;
