import type { Tutor } from "@/lib/tutors";

/**
 * An illustrated portrait of a tutor (not a photo): head and shoulders in a circle. The mouth opens with the
 * tutor's voice through the CSS variable --talk (0..1), which the call's visualiser sets on an ancestor every
 * frame; the eyes blink now and then. Both motions stop under prefers-reduced-motion.
 */
export function TutorAvatar({ tutor, size = 160, className = "" }: { tutor: Tutor; size?: number; className?: string }) {
  const { look } = tutor;
  const clip = `clip-${tutor.id}`;
  return (
    <svg viewBox="0 0 200 200" width={size} height={size} role="img" aria-label={`${tutor.name}, your tutor`}
         className={`tutor-avatar ${className}`}>
      <defs>
        <clipPath id={clip}><circle cx="100" cy="100" r="100" /></clipPath>
      </defs>
      <g clipPath={`url(#${clip})`}>
        <rect width="200" height="200" fill={look.backdrop} />
        {/* long hair falls behind the shoulders */}
        {look.style === "long" && <path d="M52 92 C48 150 56 186 70 200 L130 200 C144 186 152 150 148 92 Z" fill={look.hair} />}
        {/* shoulders and top */}
        <path d="M24 200 C28 160 60 146 100 146 C140 146 172 160 176 200 Z" fill={look.top} />
        <path d="M84 140 L84 154 C90 162 110 162 116 154 L116 140 Z" fill={look.skin} />
        <path d="M84 150 C92 158 108 158 116 150 L116 156 C108 166 92 166 84 156 Z" fill="#000" opacity="0.08" />
        {/* head */}
        <ellipse cx="100" cy="98" rx="40" ry="47" fill={look.skin} />
        <ellipse cx="60" cy="102" rx="6" ry="9" fill={look.skin} />
        <ellipse cx="140" cy="102" rx="6" ry="9" fill={look.skin} />
        {/* hair on top */}
        {look.style === "long" && <path d="M58 98 C56 62 76 46 100 46 C126 46 146 62 142 98 C134 80 120 70 100 66 C86 72 70 82 58 98 Z" fill={look.hair} />}
        {look.style === "bob" && <path d="M56 112 C50 70 72 46 100 46 C130 46 152 70 144 112 L136 112 C138 88 128 72 100 70 C80 72 64 84 64 112 Z" fill={look.hair} />}
        {look.style === "short" && <path d="M60 90 C58 60 78 48 100 48 C124 48 144 60 140 90 C132 76 118 68 100 68 C84 68 68 76 60 90 Z" fill={look.hair} />}
        {look.style === "grey" && <path d="M60 94 C58 66 74 52 100 52 C128 52 142 66 140 94 C136 84 130 80 122 78 C110 72 90 72 78 78 C70 80 64 84 60 94 Z" fill={look.hair} />}
        {/* brows */}
        <path d="M76 86 Q84 81 92 85" stroke={look.hair === "#B9B6B0" ? "#8C8984" : look.hair} strokeWidth="3" fill="none" strokeLinecap="round" />
        <path d="M108 85 Q116 81 124 86" stroke={look.hair === "#B9B6B0" ? "#8C8984" : look.hair} strokeWidth="3" fill="none" strokeLinecap="round" />
        {/* eyes (blink) */}
        <g className="tutor-eyes">
          <ellipse cx="84" cy="97" rx="4" ry="4.6" fill="#1B1B1F" />
          <ellipse cx="116" cy="97" rx="4" ry="4.6" fill="#1B1B1F" />
        </g>
        {look.glasses && (
          <g fill="none" stroke="#3A3330" strokeWidth="2.5">
            <rect x="71" y="88" width="26" height="19" rx="7" />
            <rect x="103" y="88" width="26" height="19" rx="7" />
            <path d="M97 96 L103 96" />
          </g>
        )}
        {/* nose and cheeks */}
        <path d="M100 100 Q96 113 101 115" stroke="#000" strokeOpacity="0.18" strokeWidth="2.5" fill="none" strokeLinecap="round" />
        <circle cx="76" cy="114" r="6" fill="#E26D5A" opacity="0.12" />
        <circle cx="124" cy="114" r="6" fill="#E26D5A" opacity="0.12" />
        {/* mouth: opens with --talk */}
        <g className="tutor-mouth">
          <rect x="89" y="122" width="22" height="9" rx="4.5" fill="#6E2F2A" />
        </g>
        <path d="M89 125 Q100 120 111 125" stroke={look.skin} strokeWidth="2" fill="none" opacity="0.6" />
      </g>
    </svg>
  );
}
