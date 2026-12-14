"use client";

import { createAuthClient } from "better-auth/react";

/** Browser-side auth: same origin, so no baseURL is needed. */
export const authClient = createAuthClient();
export const { signIn, signUp, signOut, useSession } = authClient;
