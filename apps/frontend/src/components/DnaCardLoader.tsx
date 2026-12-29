interface DnaCardLoaderProps {
  label: string;
  sublabel?: string;
  variant?: "card" | "compact";
  className?: string;
}

const HELIX_RUNGS = [0, 1, 2, 3, 4, 5, 6, 7];

/**
 * Inline DNA double-helix loading animation scoped strictly inside the card
 * that is actively searching, indexing, or reopening an archived report.
 * Uses BioMind quartz/mineral tokens and honors prefers-reduced-motion.
 */
export function DnaCardLoader({
  label,
  sublabel,
  variant = "card",
  className = "",
}: DnaCardLoaderProps) {
  if (variant === "compact") {
    return (
      <div
        role="status"
        aria-live="polite"
        className={`inline-flex items-center gap-2.5 ${className}`}
      >
        <div aria-hidden="true" className="bm-helix bm-helix-compact">
          {HELIX_RUNGS.slice(0, 5).map((i) => (
            <span
              key={i}
              className="bm-helix-pair"
              style={{ ["--i" as string]: i }}
            >
              <span className="bm-helix-bar" />
              <span className="bm-helix-dot bm-helix-dot-a" />
              <span className="bm-helix-dot bm-helix-dot-b" />
            </span>
          ))}
        </div>
        <span className="font-mono text-[0.7rem] text-ink-secondary">{label}</span>
      </div>
    );
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex flex-col items-center justify-center gap-3.5 py-7 text-center ${className}`}
    >
      <div aria-hidden="true" className="bm-helix">
        {HELIX_RUNGS.map((i) => (
          <span
            key={i}
            className="bm-helix-pair"
            style={{ ["--i" as string]: i }}
          >
            <span className="bm-helix-bar" />
            <span className="bm-helix-dot bm-helix-dot-a" />
            <span className="bm-helix-dot bm-helix-dot-b" />
          </span>
        ))}
      </div>
      <div className="space-y-1">
        <p className="font-mono text-xs font-semibold uppercase tracking-[0.12em] text-ink">
          {label}
        </p>
        {sublabel && (
          <p className="font-mono text-[0.68rem] text-ink-muted">{sublabel}</p>
        )}
      </div>
    </div>
  );
}
