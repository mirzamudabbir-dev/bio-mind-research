import { useEffect, useState } from "react";

interface DnaSplashProps {
  onComplete: () => void;
}

const STAGES = [
  "Initializing genomic workspace",
  "Calibrating sequence telemetry",
  "Connecting evidence pipeline",
  "Ready",
];

/**
 * Full-screen darkfield translucent DNA intro animation.
 * Loads on every tab load/refresh, honors prefers-reduced-motion,
 * and can be skipped anytime via button or Escape.
 */
export function DnaSplash({ onComplete }: DnaSplashProps) {
  const [progress, setProgress] = useState(0);
  const [exiting, setExiting] = useState(false);

  const triggerExit = () => {
    setExiting((prev) => {
      if (prev) return prev;
      window.setTimeout(onComplete, 460);
      return true;
    });
  };

  useEffect(() => {
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const duration = reduceMotion ? 600 : 2300;
    const start = performance.now();
    let rafId = 0;

    const tick = (now: number) => {
      const pct = Math.min(1, (now - start) / duration);
      setProgress(pct);
      if (pct >= 1) triggerExit();
      else rafId = window.requestAnimationFrame(tick);
    };

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") triggerExit();
    };
    window.addEventListener("keydown", onKey);
    rafId = window.requestAnimationFrame(tick);

    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  const stageIdx = Math.min(STAGES.length - 1, Math.floor(progress * STAGES.length));

  return (
    <div
      role="dialog"
      aria-label="BioMind startup animation"
      aria-modal="true"
      className={`fixed inset-0 z-50 flex flex-col justify-between overflow-hidden bg-[#07080B] text-[#F4F5F7] ${
        exiting ? "bm-splash-exiting pointer-events-none" : ""
      }`}
    >
      {/* Full-screen colorless translucent darkfield DNA visual */}
      <img
        src="/dna-studio.jpg"
        alt=""
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-90"
        style={{
          transform: `scale(${1.02 + progress * 0.07})`,
          transition: "transform 100ms linear",
        }}
      />

      {/* Subtle moving optical caustic sheen across the glass helix */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 overflow-hidden opacity-25"
      >
        <div
          className="bm-caustic-sweep h-full w-1/3"
          style={{
            background:
              "linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.22) 50%, transparent 100%)",
          }}
        />
      </div>

      {/* Soft darkfield vignette */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 72% 66% at 50% 48%, rgba(7,8,11,0.08) 0%, rgba(7,8,11,0.68) 76%, rgba(7,8,11,0.95) 100%)",
        }}
      />

      {/* Top edge bar */}
      <div className="relative z-10 flex items-center justify-between px-5 pt-[max(1.25rem,env(safe-area-inset-top))] sm:px-10 sm:py-5">
        <div className="flex items-center gap-3">
          <span className="relative block h-7 w-11 overflow-hidden rounded-[6px] border border-white/25 bg-[#07080B]">
            <img src="/dna-studio.jpg" alt="" aria-hidden="true" className="h-full w-full object-cover" />
          </span>
          <span className="bm-display text-sm font-bold tracking-tight text-white">
            Bio<span className="font-light text-white/65">Mind</span>
          </span>
        </div>
        <button
          type="button"
          onClick={triggerExit}
          className="cursor-pointer rounded-full border border-white/20 bg-black/50 px-4 py-1.5 font-mono text-[0.68rem] uppercase tracking-[0.14em] text-white/85 backdrop-blur-md transition hover:border-white/55 hover:text-white"
        >
          Skip intro
        </button>
      </div>

      {/* Bottom minimal editorial lockup */}
      <div className="relative z-10 mx-auto w-full max-w-2xl px-5 pb-[max(2rem,env(safe-area-inset-bottom))] sm:px-6 sm:pb-12">
        <div className="flex flex-col items-center gap-4 text-center">
          <h1
            className="bm-display text-4xl font-bold tracking-[-0.04em] text-white sm:text-6xl"
            style={{ textShadow: "0 8px 40px rgba(0,0,0,0.92)" }}
          >
            Bio<span className="font-light text-white/75">Mind</span>
          </h1>
          <div className="w-full max-w-md rounded-2xl border border-white/15 bg-[#07080B]/75 px-5 py-3.5 backdrop-blur-xl">
            <div className="flex items-center justify-between font-mono text-[0.65rem] uppercase tracking-[0.12em] text-white/65">
              <span>{STAGES[stageIdx]}</span>
              <span className="bm-tabular text-white">{Math.round(progress * 100)}%</span>
            </div>
            <div className="mt-2 h-0.5 w-full overflow-hidden rounded-full bg-white/15">
              <div
                className="h-full rounded-full bg-white"
                style={{ width: `${progress * 100}%` }}
              />
            </div>
            <p className="mt-2 font-mono text-[0.62rem] uppercase tracking-[0.16em] text-white/45">
              Genomic Research Intelligence
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
