"use client";

import { LineChart, LogOut } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { signOut, useSession } from "@/lib/auth-client";

/** Initial-letter button with a small menu: name, Progress, Sign out. */
export function AccountMenu({ disabled = false }: { disabled?: boolean }) {
  const { data } = useSession();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const user = data?.user;
  const initial = (user?.name || user?.email || "?").trim().charAt(0).toUpperCase();

  return (
    <div ref={box} className="relative">
      <button type="button" onClick={() => setOpen((o) => !o)} disabled={disabled} aria-label="Account"
              className="flex h-9 w-9 items-center justify-center rounded-full border border-hairline bg-white/[0.03] font-mono text-xs text-muted backdrop-blur-xl transition-colors hover:text-ink disabled:opacity-50">
        {initial}
      </button>
      {open && (
        <div className="absolute left-0 top-11 z-40 w-56 rounded-xl border border-hairline bg-surface p-1.5 shadow-[0_12px_40px_rgba(0,0,0,0.5)]">
          <div className="px-2.5 py-2">
            <p className="truncate text-sm">{user?.name}</p>
            <p className="truncate text-xs text-faint">{user?.email}</p>
          </div>
          <div className="my-1 h-px bg-hairline" />
          <Link href="/progress" onClick={() => setOpen(false)}
                className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-muted transition-colors hover:bg-white/[0.05] hover:text-ink">
            <LineChart size={15} /> My progress
          </Link>
          <button type="button"
                  onClick={async () => { await signOut(); router.replace("/login"); router.refresh(); }}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-muted transition-colors hover:bg-white/[0.05] hover:text-ink">
            <LogOut size={15} /> Sign out
          </button>
        </div>
      )}
    </div>
  );
}
