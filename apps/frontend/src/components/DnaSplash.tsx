import { useEffect, useState } from "react";
import { BrandMark } from "./BrandMark";
import { DnaHelixCanvas } from "./DnaHelixCanvas";

interface DnaSplashProps {
  onComplete: () => void;
}

const SCAN_SEQ = "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGAAACATTTTCA";

const STAGES = [
  "Initializing genomic workspace",
  "Calibrating sequence telemetry",
  "Verifying citation pipeline",
  "Ready",
];

/**
 * Full-screen cinematic 3D DNA boot sequence.
 * Plays automatically once per browser tab session (never intrusive on reload),
 * honors prefers-reduced-motion, and can be skipped anytime (button or Esc).
 */
export function DnaSplash({ onComplete }: DnaSplashProps) {
  const [progress, setProgress] = useState(0);
  const [exiting, setExiting] = useState(false);

  const triggerExit = () => {
    setExiting((prev) => {
      if (prev) return prev;
      window.setTimeout(onComplete, 480);
      return true;
    });
  };

  useEffect(() => {
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const duration = reduceMotion ? 650 : 2500;
    const start = performance.now();
    let rafId = 0;

    const tick = (now: number) => {
      const pct = Math.min(1, (now - start) / duration);
      setProgress(pct);
      if (pct >= 1) {
        triggerExit();
      } else {
        rafId = window.requestAnimationFrame(tick);
      }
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
  const visibleLen = Math.max(8, Math.round(progress * SCAN_SEQ.length));
  const seqPreview = SCAN_SEQ.slice(0, visibleLen);

  return (
    <div
      role="dialog"
      aria-label="BioMind startup animation"
      aria-modal="true"
      className={`fixed inset-0 z-50 flex flex-col justify-between overflow-hidden bg-[#050911] text-[#EDF3FB] ${
        exiting ? "bm-splash-exiting pointer-events-none" : ""
      }`}
    >
      {/* Atmospheric glows + live 3D double helix */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          backgroundImage:
            "radial-gradient(ellipse 55% 55% at 50% 50%, rgba(34,211,238,0.16), transparent 68%), radial-gradient(ellipse 40% 45% at 72% 35%, rgba(129,140,248,0.14), transparent 65%), radial-gradient(ellipse 45% 45% at 28% 68%, rgba(52,211,153,0.1), transparent 65%)",
        }}
      />
      <div className="bm-grid-bg pointer-events-none absolute inset-0 opacity-45" aria-hidden="true" />
      <div className="pointer-events-none absolute inset-0">
        <DnaHelixCanvas variant="splash" tilt={-0.34} pairs={30} speed={1.25} />
      </div>

      {/* Top bar */}
      <div className="relative z-10 flex items-center justify-between px-6 py-5 sm:px-10">
        <div className="flex items-center gap-2.5">
          <BrandMark className="size-8" />
          <span className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.18em] text-[#67E8F9]">
            B-Form Genomic Engine
          </span>
        </div>
        <button
          type="button"
          onClick={triggerExit}
          className="cursor-pointer rounded-full border border-white/20 bg-white/5 px-3.5 py-1.5 font-mono text-[0.7rem] uppercase tracking-[0.12em] text-white/80 backdrop-blur-md transition hover:border-[#22D3EE]/60 hover:bg-white/10 hover:text-white"
        >
          Skip intro
        </button>
      </div>

      {/* Center Wordmark */}
      <div className="relative z-10 mx-auto flex max-w-2xl flex-col items-center px-6 text-center">
        <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-[#22D3EE]/30 bg-[#071422]/75 px-3 py-1 font-mono text-[0.68rem] uppercase tracking-[0.14em] text-[#67E8F9] backdrop-blur-md">
          <span className="bm-live-dot size-1.5 rounded-full bg-[#34D399]" aria-hidden="true" />
          Research Intelligence Platform
        </div>
        <h1
          className="bm-display text-5xl font-bold tracking-[-0.04em] text-white sm:text-7xl"
          style={{ textShadow: "0 0 42px rgba(34,211,238,0.28)" }}
        >
          Bio<span className="text-[#22D3EE]">Mind</span>
        </h1>
        <p className="mt-3 max-w-md text-sm text-[#B5C5D9] sm:text-base">
          Evidence-backed DNA sequence and variant analysis powered by hybrid scientific retrieval.
        </p>

        {/* Live sequence scan bar */}
        <div className="mt-7 w-full max-w-md rounded-xl border border-white/12 bg-[#070E1A]/80 p-3.5 backdrop-blur-md">
          <div className="flex items-center justify-between font-mono text-[0.65rem] uppercase tracking-[0.12em] text-[#8297B2]">
            <span>{STAGES[stageIdx]}</span>
            <span className="bm-tabular text-[#67E8F9]">{Math.round(progress * 100)}%</span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
            <div
              className="h-full rounded-full transition-[width] duration-75"
              style={{
                width: `${progress * 100}%`,
                backgroundImage: "linear-gradient(90deg, #22D3EE 0%, #34D399 55%, #818CF8 100%)",
              }}
            />
          </div>
          <p className="mt-2.5 truncate font-mono text-[0.7rem] tracking-[0.12em]">
            <span className="text-[#8297B2]">5&prime;-</span>
            {seqPreview.split("").map((ch, idx) => (
              <span
                key={idx}
                style={{
                  color:
                    ch === "A"
                      ? "#34D399"
                      : ch === "T"
                        ? "#FB7185"
                        : ch === "C"
                          ? "#38BDF8"
                          : "#FBBF24",
                }}
              >
                {ch}
              </span>
            ))}
            <span className="text-[#8297B2]">-3&prime;</span>
          </p>
        </div>
      </div>

      {/* Bottom footer legend */}
      <div className="relative z-10 flex flex-wrap items-center justify-center gap-5 px-6 py-5 font-mono text-[0.65rem] uppercase tracking-[0.12em] text-[#8297B2]">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2 rounded-full bg-[#34D399]" aria-hidden="true" /> Adenine (A)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2 rounded-full bg-[#FB7185]" aria-hidden="true" /> Thymine (T)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2 rounded-full bg-[#38BDF8]" aria-hidden="true" /> Cytosine (C)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2 rounded-full bg-[#FBBF24]" aria-hidden="true" /> Guanine (G)
        </span>
      </div>
    </div>
  );
}
