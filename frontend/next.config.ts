import type { NextConfig } from "next";

process.env.COPILOTKIT_TELEMETRY_DISABLED ??= "true";

const backendUrl = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  experimental: {
    // The CLI path can lose captured --showConfig output under Node.js 24.
    // The TypeScript compiler API performs the same build-time check reliably.
    useTypeScriptCli: false,
  },
  async rewrites() {
    return [{ source: "/backend-api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
