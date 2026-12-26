interface BrandMarkProps {
  className?: string;
}

/**
 * Minimal geometric BioMind emblem representing colorless, translucent
 * double-helix DNA under darkfield illumination. Decorative only.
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
        <linearGradient id="bm-logo-bg-v4" x1="0" y1="0" x2="40" y2="40" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#090B0F" />
          <stop offset="100%" stopColor="#1A1E26" />
        </linearGradient>
        <linearGradient id="bm-quartz-a" x1="10" y1="8" x2="30" y2="32" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.96" />
          <stop offset="100%" stopColor="#CBD5E1" stopOpacity="0.72" />
        </linearGradient>
        <linearGradient id="bm-quartz-b" x1="30" y1="8" x2="10" y2="32" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#E2E8F0" stopOpacity="0.88" />
          <stop offset="100%" stopColor="#94A3B8" stopOpacity="0.58" />
        </linearGradient>
      </defs>
      <rect width="40" height="40" rx="11" fill="url(#bm-logo-bg-v4)" />
      <rect
        x="0.75"
        y="0.75"
        width="38.5"
        height="38.5"
        rx="10.25"
        stroke="white"
        strokeOpacity="0.22"
        strokeWidth="1.25"
      />
      <path
        d="M11 8.5C11 16 29 24 29 31.5"
        stroke="url(#bm-quartz-a)"
        strokeWidth="2.3"
        strokeLinecap="round"
      />
      <path
        d="M29 8.5C29 16 11 24 11 31.5"
        stroke="url(#bm-quartz-b)"
        strokeWidth="2.3"
        strokeLinecap="round"
      />
      <path d="M13 12.5H27M15.5 20H24.5M13 27.5H27" stroke="#FFFFFF" strokeOpacity="0.48" strokeWidth="1.5" strokeLinecap="round" />
      <circle cx="11" cy="8.5" r="2.3" fill="#FFFFFF" />
      <circle cx="29" cy="8.5" r="2.3" fill="#E2E8F0" />
      <circle cx="11" cy="31.5" r="2.3" fill="#E2E8F0" />
      <circle cx="29" cy="31.5" r="2.3" fill="#FFFFFF" />
      <circle cx="20" cy="20" r="1.9" fill="#FFFFFF" />
    </svg>
  );
}
