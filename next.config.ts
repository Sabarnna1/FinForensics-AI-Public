import type { NextConfig } from "next";

const mode = (process.env.FINFORENSICS_RELEASE_MODE ?? "local").trim().toLowerCase();
const hosted = mode === "competition-hosted";
if (!["local", "competition-hosted"].includes(mode) || process.env.FINFORENSICS_STATIC === "1") {
  throw new Error("Unsupported release mode.");
}

if (hosted) {
  if (process.env.NEXT_PUBLIC_API_URL || process.env.NEXT_PUBLIC_BASE_PATH) {
    throw new Error("Hosted competition requests must use the gateway origin.");
  }
} else {
  const api = new URL(process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000");
  if (!["localhost", "127.0.0.1"].includes(api.hostname) || !["http:", "https:"].includes(api.protocol)
    || api.username || api.password || api.pathname !== "/" || api.search || api.hash) {
    throw new Error("NEXT_PUBLIC_API_URL must be a loopback origin.");
  }
}

const config: NextConfig = {
  distDir: process.env.FINFORENSICS_E2E_DIST || ".next",
  typescript: { tsconfigPath: process.env.FINFORENSICS_E2E_TSCONFIG || "tsconfig.json" },
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || "",
  devIndicators: false,
  agentRules: false,
  poweredByHeader: false,
  env: { FINFORENSICS_FRONTEND_MODE: mode },
  ...(hosted ? { output: "export" } : { headers: async () => {
    return [{ source: "/:path*", headers: [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "no-referrer" },
    ] }];
  } }),
};

export default config;
