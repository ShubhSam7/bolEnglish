import { getSessionCookie } from "better-auth/cookies";
import { NextResponse, type NextRequest } from "next/server";

/**
 * Signed-out visitors on app pages go to /login (and come back afterwards). "/" stays public: it shows the
 * landing page to visitors and the Practice Hub to signed-in learners. This is only a fast presence check on
 * the session cookie; the real check happens server-side (Better Auth for /api/auth, FastAPI verifies the
 * signed cookie against the session table for every /api route that needs an account).
 */
export function proxy(request: NextRequest) {
  if (getSessionCookie(request)) return NextResponse.next();
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname + request.nextUrl.search);
  return NextResponse.redirect(login);
}

export const config = { matcher: ["/call", "/onboarding", "/progress", "/report/:path*", "/text"] };
