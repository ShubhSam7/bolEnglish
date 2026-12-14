import { getSessionCookie } from "better-auth/cookies";
import { NextResponse, type NextRequest } from "next/server";

/**
 * Signed-out visitors go to /login. This is only a fast presence check on the session cookie;
 * the real check happens server-side (Better Auth for /api/auth, FastAPI verifies the signed
 * cookie against the session table for /api/offer and /api/progress).
 */
export function proxy(request: NextRequest) {
  if (getSessionCookie(request)) return NextResponse.next();
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname);
  return NextResponse.redirect(login);
}

export const config = { matcher: ["/", "/text", "/progress"] };
