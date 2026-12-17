"use client";

import { Check, ChevronDown } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

export interface PillOption {
  value: string;
  label: string;
}

/**
 * A pill-shaped dropdown drawn in the theme (no native menu): a faint label, the value, a chevron, and a
 * listbox panel underneath. Keyboard: Enter/Space/ArrowDown open; arrows move; Enter picks; Escape closes.
 * Closes on an outside click.
 */
export function PillSelect({ label, value, onChange, options }: {
  label: string; value: string; onChange: (v: string) => void; options: PillOption[];
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const id = useId();
  const selected = Math.max(0, options.findIndex((o) => o.value === value));

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    window.addEventListener("mousedown", close);
    list.current?.focus();
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const show = () => { setActive(selected); setOpen(true); };
  const pick = (i: number) => {
    onChange(options[i].value);
    setOpen(false);
    button.current?.focus();
  };

  const onButtonKey = (e: KeyboardEvent) => {
    if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) { e.preventDefault(); show(); }
  };
  const onListKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(options.length - 1, a + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
    else if (e.key === "Home") { e.preventDefault(); setActive(0); }
    else if (e.key === "End") { e.preventDefault(); setActive(options.length - 1); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(active); }
    else if (e.key === "Escape" || e.key === "Tab") { setOpen(false); button.current?.focus(); }
  };

  return (
    <div ref={box} className="relative max-w-full">
      <button ref={button} type="button" aria-haspopup="listbox" aria-expanded={open} aria-controls={`${id}-list`}
              onClick={() => (open ? setOpen(false) : show())} onKeyDown={onButtonKey}
              className={`flex h-10 max-w-full items-center gap-2 rounded-full border bg-surface pl-4 pr-3.5 text-sm shadow-[var(--shadow)] transition-colors ${
                open ? "border-accent" : "border-hairline hover:border-hairline-strong"
              }`}>
        <span className="shrink-0 text-faint">{label}</span>
        <span className="truncate font-medium text-ink">{options[selected]?.label}</span>
        <ChevronDown size={15} className={`shrink-0 text-faint transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <ul ref={list} id={`${id}-list`} role="listbox" aria-label={label} tabIndex={-1} onKeyDown={onListKey}
            aria-activedescendant={`${id}-opt-${active}`}
            className="animate-card-in absolute left-1/2 top-12 z-30 max-h-72 min-w-[13rem] -translate-x-1/2 overflow-y-auto rounded-xl border border-hairline bg-surface p-1.5 shadow-[var(--shadow)] outline-none">
          {options.map((o, i) => {
            const isSel = i === selected;
            return (
              <li key={o.value} id={`${id}-opt-${i}`} role="option" aria-selected={isSel}
                  onMouseEnter={() => setActive(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(i)}
                  className={`flex cursor-pointer items-center justify-between gap-6 rounded-lg px-3 py-2 text-sm ${
                    i === active ? "bg-hover text-ink" : "text-muted"
                  } ${isSel ? "font-medium text-ink" : ""}`}>
                <span className="truncate">{o.label}</span>
                {isSel && <Check size={15} className="shrink-0 text-accent" />}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
