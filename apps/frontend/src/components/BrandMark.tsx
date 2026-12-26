interface BrandMarkProps {
  className?: string;
}

/**
 * Geometric BioMind double-helix node emblem. Decorative only.
 */
export function BrandMark({ className = "size-8" }: BrandMarkProps) {
  return (
    <svg
      viewBox="0 0 40 40"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      className={`shrink-0 ${className}`}
    >
      <defs>
        <linearGradient id="bm-logo-bg" x1="0" y1="0" x2="40" y2="40" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#081322" />
          <stop offset="55%" stopColor="#0C2238" />
          <stop offset="100%" stopColor="#0B3B3A" />
        </linearGradient>
        <linearGradient id="bm-strand-a" x1="8" y1="8" x2="32" y2="32" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#22D3EE" />
          <stop offset="100%" stopColor="#34D399" />
        </linearGradient>
        <linearGradient id="bm-strand-b" x1="32" y1="8" x2="8" y2="32" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#818CF8" />
          <stop offset="100%" stopColor="#22D3EE" />
        </linearGradient>
      </defs>
      <rect width="40" height="40" rx="11" fill="url(#bm-logo-bg)" />
      <rect
        x="0.75"
        y="0.75"
        width="38.5"
        height="38.5"
        rx="10.25"
        stroke="#22D3EE"
        strokeOpacity="0.35"
        strokeWidth="1.25"
      />
      {/* Helix backbone curves */}
      <path
        d="M11 8.5C11 16 29 24 29 31.5"
        stroke="url(#bm-strand-a)"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <path
        d="M29 8.5C29 16 11 24 11 31.5"
        stroke="url(#bm-strand-b)"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      {/* Base-pair rungs */}
      <path
        d="M13 12.5H27M15.5 20H24.5M13 27.5H27"
        stroke="#E2F8FF"
        strokeOpacity="0.72"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeDasharray="4.5 2.5"
      />
      {/* Glow nucleotide anchors */}
      <circle cx="11" cy="8.5" r="2.6" fill="#22D3EE" />
      <circle cx="29" cy="8.5" r="2.6" fill="#818CF8" />
      <circle cx="11" cy="31.5" r="2.6" fill="#22D3EE" />
      <circle cx="29" cy="31.5" r="2.6" fill="#34D399" />
      <circle cx="20" cy="20" r="2.1" fill="#FFFFFF" />
    </svg>
  );
}
