interface BrandMarkProps {
  className?: string;
}

/**
 * Minimal geometric BioMind emblem in real CPK / DNA base colors
 * (Sapphire C, Amber-Gold G/P, Emerald A, Ruby T). Decorative only.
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
        <linearGradient id="bm-logo-bg-v3" x1="0" y1="0" x2="40" y2="40" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#090D14" />
          <stop offset="100%" stopColor="#141C2B" />
        </linearGradient>
        <linearGradient id="bm-strand-sapphire" x1="10" y1="8" x2="30" y2="32" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#3B82F6" />
          <stop offset="100%" stopColor="#60A5FA" />
        </linearGradient>
        <linearGradient id="bm-strand-amber" x1="30" y1="8" x2="10" y2="32" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#F59E0B" />
          <stop offset="100%" stopColor="#FBBF24" />
        </linearGradient>
      </defs>
      <rect width="40" height="40" rx="11" fill="url(#bm-logo-bg-v3)" />
      <rect
        x="0.75"
        y="0.75"
        width="38.5"
        height="38.5"
        rx="10.25"
        stroke="white"
        strokeOpacity="0.16"
        strokeWidth="1.25"
      />
      <path
        d="M11 8.5C11 16 29 24 29 31.5"
        stroke="url(#bm-strand-sapphire)"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <path
        d="M29 8.5C29 16 11 24 11 31.5"
        stroke="url(#bm-strand-amber)"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <path d="M13 12.5H27" stroke="#22C55E" strokeOpacity="0.85" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M15.5 20H24.5" stroke="#F43F5E" strokeOpacity="0.85" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M13 27.5H27" stroke="#3B82F6" strokeOpacity="0.85" strokeWidth="1.8" strokeLinecap="round" />
      <circle cx="11" cy="8.5" r="2.6" fill="#3B82F6" />
      <circle cx="29" cy="8.5" r="2.6" fill="#F59E0B" />
      <circle cx="11" cy="31.5" r="2.6" fill="#F59E0B" />
      <circle cx="29" cy="31.5" r="2.6" fill="#22C55E" />
      <circle cx="20" cy="20" r="2.0" fill="#FFFFFF" />
    </svg>
  );
}
