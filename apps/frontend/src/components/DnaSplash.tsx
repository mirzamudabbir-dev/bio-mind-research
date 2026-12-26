import { lazy, Suspense, useEffect, useState } from "react";
import { BrandMark } from "./BrandMark";

const RealDna3D = lazy(() =>
  import("./RealDna3D").then((m) => ({ default: m.RealDna3D })),
);

interface DnaSplashProps {
  onComplete: () => void;
}

const SCAN_SEQ = "CGCGAATTCGCG · PDB 1BNA · 1.9 Å X-RAY B-DNA";

const STAGES = [
  "Loading crystal structure 1BNA",
  "Calibrating research workspace",
  "Connecting evidence pipeline",
  "Ready",
];

/**
 * Full-screen cinematic B-DNA intro sequence combining the studio macro render
 * with the live WebGL Three.js PDB: 1BNA crystal structure.
 * Plays automatically once per browser tab session; skippable anytime (button / Esc).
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
    const duration = reduceMotion ? 700 : 2800;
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
      className={`fixed inset-0 z-50 flex flex-col justify-between overflow-hidden bg-[#080B10] text-[#F1F5F9] ${
        exiting ? "bm-splash-exiting pointer-events-none" : ""
      }`}
    >
      {/* Layer 1: Instant photorealistic CPK DNA studio backdrop */}
      <img
        src="/dna-studio.jpg"
        alt=""
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-85"
        style={{
          transform: `scale(${1.02 + progress * 0.06})`,
          transition: "transform 100ms linear",
        }}
      />

      {/* Layer 2: Soft cinematic vignette */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 68% 62% at 50% 48%, rgba(8,11,16,0.12) 0%, rgba(8,11,16,0.72) 72%, rgba(8,11,16,0.96) 100%)",
        }}
      />

      {/* Layer 3: Live WebGL 3D crystal structure overlaid for true parallax depth */}
      <div className="pointer-events-none absolute inset-0 opacity-80">
        <Suspense fallback={null}>
          <RealDna3D
            mode="splash"
            interactive={false}
            tiltZ={-0.62}
            distance={40}
            speed={1.35}
            particles
          />
        </Suspense>
      </div>

      {/* Top edge bar */}
      <div className="relative z-10 flex items-center justify-between px-6 py-5 sm:px-10">
        <div className="flex items-center gap-2.5">
          <BrandMark className="size-8" />
          <span className="bm-display text-sm font-bold tracking-tight text-white">
            Bio<span className="text-[#4F8DF9]">Mind</span>
          </span>
        </div>
        <button
          type="button"
          onClick={triggerExit}
          className="cursor-pointer rounded-full border border-white/20 bg-black/45 px-4 py-1.5 font-mono text-[0.68rem] uppercase tracking-[0.14em] text-white/85 backdrop-blur-md transition hover:border-[#4F8DF9]/70 hover:text-white"
        >
          Skip intro
        </button>
      </div>

      {/* Bottom editorial lockup */}
      <div className="relative z-10 mx-auto w-full max-w-3xl px-6 pb-10 sm:pb-12">
        <div className="flex flex-col items-center gap-4 text-center">
          <h1
            className="bm-display text-4xl font-bold tracking-[-0.04em] text-white sm:text-6xl"
            style={{ textShadow: "0 6px 36px rgba(0,0,0,0.88)" }}
          >
            Bio<span className="text-[#4F8DF9]">Mind</span>
          </h1>
          <div className="w-full max-w-md rounded-2xl border border-white/15 bg-[#080B10]/78 px-5 py-3.5 backdrop-blur-xl">
            <div className="flex items-center justify-between font-mono text-[0.65rem] uppercase tracking-[0.12em] text-[#A9B8CA]">
              <span>{STAGES[stageIdx]}</span>
              <span className="bm-tabular text-[#8BB8FF]">{Math.round(progress * 100)}%</span>
            </div>
            <div className="mt-2 h-1 w-full overflow-hidden rounded-full bg-white/12">
              <div
                className="h-full rounded-full"
                style={{
                  width: `${progress * 100}%`,
                  backgroundImage:
                    "linear-gradient(90deg, #3B82F6 0%, #22C55E 35%, #F59E0B 70%, #F43F5E 100%)",
                }}
              />
            </div>
            <p className="mt-2 font-mono text-[0.62rem] uppercase tracking-[0.16em] text-[#8B9BB0]">
              {SCAN_SEQ}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-4 font-mono text-[0.62rem] uppercase tracking-[0.12em] text-[#A9B8CA]">
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-[#22C55E]" aria-hidden="true" /> Adenine (A)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-[#F43F5E]" aria-hidden="true" /> Thymine (T)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-[#3B82F6]" aria-hidden="true" /> Cytosine (C)
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-[#F59E0B]" aria-hidden="true" /> Guanine (G)
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
