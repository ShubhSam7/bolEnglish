"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { Landing } from "@/components/Landing";
import { PracticeHub } from "@/components/PracticeHub";
import { getProfile, getProgress, needsSignIn } from "@/lib/api";
import { useSession } from "@/lib/auth-client";
import type { Profile, ProgressResponse } from "@/types/bolenglish";

function Loading() {
  return (
    <div className="flex h-screen items-center justify-center">
      <Loader2 size={18} className="animate-spin text-faint" aria-label="Loading" />
    </div>
  );
}

/** Signed in: onboarding first if it isn't done, then the Practice Hub. */
function SignedInHome({ name }: { name?: string }) {
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [progress, setProgress] = useState<ProgressResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getProfile().then((p) => {
      if (!p.onboarded_at) router.replace("/onboarding");
      else setProfile(p);
    }).catch((e) => {
      if (needsSignIn(e)) router.replace("/login");
      else setError(e instanceof Error ? e.message : String(e));
    });
    // The hub still works without progress (new learner, or the database is slow): it uses starter lessons.
    getProgress().then(setProgress).catch(() => setProgress(null));
  }, [router]);

  if (error) {
    return (
      <AppShell>
        <div className="mx-auto max-w-xl px-6 pt-24 text-center">
          <p className="font-serif text-3xl">Can&rsquo;t reach the studio.</p>
          <p className="mt-3 text-sm text-muted">{error}</p>
        </div>
      </AppShell>
    );
  }
  if (!profile) return <Loading />;
  return (
    <AppShell>
      <PracticeHub name={name} profile={profile} progress={progress} />
    </AppShell>
  );
}

/** "/" is public: visitors see the landing page, learners their Practice Hub. */
export default function Home() {
  const { data, isPending } = useSession();
  if (isPending) return <Loading />;
  if (!data) return <Landing />;
  return <SignedInHome name={data.user.name} />;
}
