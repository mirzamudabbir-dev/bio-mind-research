interface DnaCardLoaderProps {
  label: string;
  sublabel?: string;
  variant?: "card" | "compact";
  className?: string;
}

/**
 * Inline card-scoped DNA loading animation reusing the exact main hero /
 * workbench visual (`/dna-studio.jpg` + `bm-ambient-drift` + `bm-caustic-sweep`).
 * Always stays strictly inside the loading card — never full-screen.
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
        className={`flex items-center gap-3 ${className}`}
      >
        <div className="relative h-7 w-12 shrink-0 overflow-hidden rounded-[6px] border border-line bg-[#07080B]">
          <img
            src="/dna-studio.jpg"
            alt=""
            aria-hidden="true"
            className="bm-ambient-drift pointer-events-none h-full w-full object-cover opacity-90"
          />
          <div
            aria-hidden="true"
            className="bm-caustic-sweep pointer-events-none absolute inset-y-0 left-0 w-1/2"
            style={{
              background:
                "linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.34) 50%, transparent 100%)",
            }}
          />
        </div>
        <span className="font-mono text-[0.72rem] text-ink-secondary">{label}</span>
      </div>
    );
  }

  return (
    <div
      role="status"
      aria-live="polite"
      className={`relative overflow-hidden rounded-xl border border-line bg-[#07080B] ${className}`}
    >
      <img
        src="/dna-studio.jpg"
        alt=""
        aria-hidden="true"
        className="bm-ambient-drift pointer-events-none absolute inset-0 h-full w-full object-cover opacity-80"
      />
      <div
        aria-hidden="true"
        className="bm-caustic-sweep pointer-events-none absolute inset-y-0 left-0 w-1/3"
        style={{
          background:
            "linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.28) 50%, transparent 100%)",
        }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 75% 75% at 50% 50%, rgba(7,8,11,0.28) 0%, rgba(7,8,11,0.78) 100%)",
        }}
      />
      <div className="relative z-10 flex min-h-32 flex-col items-center justify-center gap-1.5 px-5 py-7 text-center">
        <p
          className="font-mono text-xs font-semibold uppercase tracking-[0.14em] text-[#F4F5F7]"
          style={{ textShadow: "0 2px 12px rgba(0,0,0,0.85)" }}
        >
          {label}
        </p>
        {sublabel && (
          <p
            className="font-mono text-[0.68rem] text-[#C6CCD4]"
            style={{ textShadow: "0 2px 10px rgba(0,0,0,0.85)" }}
          >
            {sublabel}
          </p>
        )}
      </div>
    </div>
  );
}
