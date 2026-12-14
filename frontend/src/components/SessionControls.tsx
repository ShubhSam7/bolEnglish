"use client";

import { ChevronDown, Keyboard } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { AccountMenu } from "@/components/AccountMenu";
import { scenarioLabel } from "@/lib/api";
import type { Level } from "@/types/bolenglish";

interface Props {
  scenarios: string[];
  scenario: string;
  level: Level;
  disabled: boolean;
  onScenario: (s: string) => void;
  onLevel: (l: Level) => void;
}

const LEVELS: { value: Level; label: string }[] = [
  { value: "beginner", label: "Beginner" },
  { value: "intermediate", label: "Intermediate" },
  { value: "advanced", label: "Advanced" },
];

function Pill({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="relative flex h-9 items-center rounded-full border border-hairline bg-white/[0.03] pl-3.5 pr-8 text-sm text-muted backdrop-blur-xl transition-colors focus-within:border-hairline-strong hover:text-ink has-[:disabled]:opacity-50">
      <span className="sr-only">{label}</span>
      {children}
      <ChevronDown size={14} className="pointer-events-none absolute right-3 text-faint" />
    </label>
  );
}

const selectCls = "cursor-pointer appearance-none bg-transparent capitalize outline-none disabled:cursor-not-allowed [&>option]:bg-surface";

/** Floating pills, top-left of the stage (no navbar). Locked during a call. */
export function SessionControls({ scenarios, scenario, level, disabled, onScenario, onLevel }: Props) {
  return (
    <div className="absolute left-5 top-5 z-10 flex flex-wrap items-center gap-2">
      <AccountMenu disabled={disabled} />
      <Pill label="Practice scenario">
        <select className={selectCls} value={scenario} disabled={disabled || scenarios.length === 0}
                onChange={(e) => onScenario(e.target.value)}>
          {scenarios.length === 0 && <option value={scenario}>{scenarioLabel(scenario)}</option>}
          {scenarios.map((s) => <option key={s} value={s}>{scenarioLabel(s)}</option>)}
        </select>
      </Pill>
      <Pill label="Level">
        <select className={selectCls} value={level} disabled={disabled}
                onChange={(e) => onLevel(e.target.value as Level)}>
          {LEVELS.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
        </select>
      </Pill>
      {disabled ? (
        <span className="flex h-9 items-center gap-1.5 px-2 text-sm text-faint opacity-50" title="End the call first">
          <Keyboard size={14} /> Text mode
        </span>
      ) : (
        <Link href="/text" className="flex h-9 items-center gap-1.5 rounded-full px-2 text-sm text-faint transition-colors hover:text-ink">
          <Keyboard size={14} /> Text mode
        </Link>
      )}
    </div>
  );
}
