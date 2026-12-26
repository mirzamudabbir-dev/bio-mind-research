interface BrandMarkProps {
  className?: string;
}

/**
 * Minimal geometric BioMind emblem representing paired genomic strands
 * and precision base-pair nodes. Decorative only.
 */
export function BrandMark({ className = "size-8" }: BrandMarkProps) {
  return (
    <svg
      viewBox="0 0 36 36"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className={`shrink-0 ${className}`}
    >
      <defs>
        <linearGradient id="bm-mark-bg" x1="0" y1="0" x2="36" y2="36" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0F2B4E" />
          <stop offset="65%" stopColor="#173C6A" />
          <stop offset="100%" stopColor="#0E6B5C" />
        </linearGradient>
      </defs>
      <rect width="36" height="36" rx="9" fill="url(#bm-mark-bg)" />
      <rect
        x="0.75"
        y="0.75"
        width="34.5"
        height="34.5"
        rx="8.25"
        stroke="white"
        strokeOpacity="0.16"
        strokeWidth="1.5"
      />
      {/* Paired strand arcs */}
      <path
        d="M11 9.5C15.5 13 20.5 13 25 9.5M11 26.5C15.5 23 20.5 23 25 26.5"
        stroke="white"
        strokeOpacity="0.88"
        strokeWidth="2"
        strokeLinecap="round"
      />
      {/* Central crossover rungs */}
      <path
        d="M13.5 14.5H22.5M12 18H24M13.5 21.5H22.5"
        stroke="#A7F3D0"
        strokeOpacity="0.92"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
      {/* Nucleotide anchor nodes */}
      <circle cx="11" cy="9.5" r="2.1" fill="#FFFFFF" />
      <circle cx="25" cy="9.5" r="2.1" fill="#FFFFFF" />
      <circle cx="11" cy="26.5" r="2.1" fill="#FFFFFF" />
      <circle cx="25" cy="26.5" r="2.1" fill="#FFFFFF" />
    </svg>
  );
}
