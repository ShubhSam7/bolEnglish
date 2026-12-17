import type { ReactNode } from "react";

/**
 * A numbered editorial section header: hairline on top, the muted mono index ("01") with the title on the left,
 * and an optional note or link on the right.
 */
export function SectionHead({ index, title, aside, id, large = false }: {
  index: string; title: ReactNode; aside?: ReactNode; id?: string; large?: boolean;
}) {
  return (
    <div className="grid gap-4 border-t border-hairline pt-5 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] md:items-start md:gap-10">
      <div className="flex items-baseline gap-4">
        <span className="section-index shrink-0">{index}</span>
        <h2 id={id} className={`display leading-[1.05] ${large ? "text-[clamp(30px,4vw,44px)]" : "text-[clamp(24px,2.6vw,30px)]"}`}>
          {title}
        </h2>
      </div>
      {aside && <div className="text-[15px] leading-relaxed text-muted md:max-w-md md:justify-self-end">{aside}</div>}
    </div>
  );
}

/** Small mono label used above values (Avoid, Natural, Duration...). */
export function Label({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <p className={`font-mono text-[10px] uppercase tracking-[0.14em] text-faint ${className}`}>{children}</p>;
}
