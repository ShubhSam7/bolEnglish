"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { AppShell } from "@/components/AppShell";
import { LandingPage } from "@/components/LandingPage";
import { PracticeHub } from "@/components/PracticeHub";
import { useCachedResource } from "@/hooks/useCachedResource";
import { getProfile, getProgress, needsSignIn } from "@/lib/api";
import { useSession } from "@/lib/auth-client";
import type { Profile, ProgressResponse } from "@/types/bolenglish";

function Loading() {
  return (
    <div className="flex h-dvh items-center justify-center">
      <Loader2 size={18} className="animate-spin text-faint" aria-label="Loading" />
    </div>
  );
}

/** Signed in: onboarding first if it isn't done, then the Practice Hub (instant from the cached copy). */
function SignedInHome({ name }: { name?: string }) {
  const router = useRouter();
  const profileRes = useCachedResource<Profile>("profile", getProfile);
  const progressRes = useCachedResource<ProgressResponse>("progress", getProgress);
  const profile = profileRes.data;

  // Decide on the fresh answer only: a cached profile may be from before onboarding finished.
  useEffect(() => {
    if (profileRes.isFresh && profile && !profile.onboarded_at) router.replace("/onboarding");
  }, [profileRes.isFresh, profile, router]);
  useEffect(() => {
    if (needsSignIn(profileRes.error)) router.replace("/login");
  }, [profileRes.error, router]);

  if (profileRes.error && !profile && !needsSignIn(profileRes.error)) {
    return (
      <AppShell>
        <div className="mx-auto max-w-xl px-6 pt-24 text-center">
          <p className="display text-3xl">Can&rsquo;t reach the studio.</p>
          <p className="mt-3 text-sm text-muted">{profileRes.error.message}</p>
        </div>
      </AppShell>
    );
  }
  if (!profile?.onboarded_at) return <Loading />;
  // The hub works without progress (new learner, or still loading): it shows placeholders and starter lessons.
  return (
    <AppShell>
      <PracticeHub name={name} profile={profile} progress={progressRes.data} />
    </AppShell>
  );
}

/** "/" is public: visitors see the landing page, learners their Practice Hub. */
export default function Home() {
  const { data, isPending } = useSession();
  if (isPending) return <Loading />;
  if (!data) return <LandingPage />;
  return <SignedInHome name={data.user.name} />;
}
