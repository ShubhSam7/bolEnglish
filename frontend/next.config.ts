import path from "node:path";

import type { NextConfig } from "next";

// Env: frontend/.env.local is a symlink to the repo's root .env (DATABASE_URL, BETTER_AUTH_SECRET, ...),
// the same file FastAPI reads, so the two servers can't disagree about the secret or the database.
// Create it once with:  ln -s ../.env frontend/.env.local

// FastAPI (uvicorn backend.app.main:app) serves every /api route; proxying keeps the browser on
// one origin in dev, so there is no CORS round-trip. Override with BACKEND_URL if it runs elsewhere.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

// Hosts (e.g. an ngrok tunnel) allowed to load dev resources such as hot reload; taken from the same
// BETTER_AUTH_TRUSTED_ORIGINS list the auth config uses.
const devOrigins = (process.env.BETTER_AUTH_TRUSTED_ORIGINS ?? "")
  .split(",").map((o) => o.trim().replace(/^https?:\/\//, "")).filter(Boolean);

const nextConfig: NextConfig = {
  allowedDevOrigins: devOrigins,
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    // Pin the workspace root to this folder: otherwise Turbopack may infer the repo root and write build
    // files to a stray .next outside frontend/.
    root: path.join(__dirname),
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    // Everything under /api goes to FastAPI except /api/auth/*, which Better Auth serves here.
    return [{ source: "/api/:path((?!auth(?:/|$)).*)", destination: `${BACKEND_URL}/api/:path` }];
  },
};

export default nextConfig;
