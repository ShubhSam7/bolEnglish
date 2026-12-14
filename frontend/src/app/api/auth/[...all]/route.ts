import { toNextJsHandler } from "better-auth/next-js";

import { auth } from "@/lib/auth";

// Better Auth's endpoints (/api/auth/sign-up/email, /sign-in/email, /get-session, /sign-out, ...).
// next.config.ts keeps /api/auth/* here; every other /api/* path goes to FastAPI.
export const { GET, POST } = toNextJsHandler(auth);
