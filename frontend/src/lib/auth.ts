import { dash } from "@better-auth/infra";
import { betterAuth } from "better-auth";
import { nextCookies } from "better-auth/next-js";
import { Pool } from "pg";

/**
 * Sign-in (email + password) with Better Auth. Users and sessions live in Neon (DATABASE_URL), in
 * Better Auth's own tables ("user", "session", "account", "verification"). FastAPI verifies the same
 * signed session cookie against the "session" table (backend/app/auth.py), so a call knows who is on it.
 */
export const auth = betterAuth({
  database: new Pool({ connectionString: process.env.DATABASE_URL, max: 5 }),
  secret: process.env.BETTER_AUTH_SECRET,
  baseURL: process.env.BETTER_AUTH_URL,
  // Extra origins allowed to call /api/auth, e.g. an ngrok tunnel for the Better Auth dashboard.
  trustedOrigins: (process.env.BETTER_AUTH_TRUSTED_ORIGINS ?? "").split(",").map((o) => o.trim()).filter(Boolean),
  emailAndPassword: { enabled: true, minPasswordLength: 8, autoSignIn: true },
  session: {
    expiresIn: 60 * 60 * 24 * 30,        // stay signed in for 30 days
    updateAge: 60 * 60 * 24,             // refresh the expiry at most once a day
  },
  plugins: [
    // Optional hosted admin dashboard (dash.better-auth.com): only active when BETTER_AUTH_API_KEY is set.
    ...(process.env.BETTER_AUTH_API_KEY ? [dash()] : []),
    nextCookies(),                      // keep last: lets server actions set the session cookie
  ],
});

export type Session = typeof auth.$Infer.Session;
