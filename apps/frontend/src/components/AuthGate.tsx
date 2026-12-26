import { lazy, Suspense, useState } from "react";
import { supabase } from "../supabase";
import { BrandMark } from "./BrandMark";
import { ThemeToggle } from "./ThemeToggle";

const RealDna3D = lazy(() =>
  import("./RealDna3D").then((m) => ({ default: m.RealDna3D })),
);

export function AuthGate() {
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [visualMode, setVisualMode] = useState<"3d" | "studio">("studio");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [paused, setPaused] = useState(false);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!supabase) {
      setError("Supabase login is not configured yet.");
      return;
    }
    if (!email.trim() || !password) {
      setError("Please enter both your email and password.");
      return;
    }

    setBusy(true);
    try {
      if (mode === "signin") {
        const { error: err } = await supabase.auth.signInWithPassword({
          email: email.trim(),
          password,
        });
        if (err) throw err;
      } else {
        const { data, error: err } = await supabase.auth.signUp({
          email: email.trim(),
          password,
          options: {
            data: { display_name: displayName.trim() || email.trim().split("@")[0] },
          },
        });
        if (err) throw err;
        if (!data.session) {
          setNotice("Account created! Please check your email to confirm, then sign in.");
          setMode("signin");
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-dvh bg-canvas lg:grid-cols-12">
      {/* Left: Photorealistic DNA sculpture + interactive PDB:1BNA 3D WebGL toggle */}
      <aside className="relative hidden overflow-hidden bg-[#080B10] text-[#F1F5F9] lg:col-span-7 lg:flex lg:flex-col lg:justify-between">
        {/* Background studio macro render */}
        <img
          src="/dna-studio.jpg"
          alt=""
          aria-hidden="true"
          className={`pointer-events-none absolute inset-0 h-full w-full object-cover transition-opacity duration-500 ${
            visualMode === "studio" ? "opacity-95" : "opacity-15"
          }`}
        />

        {/* Interactive real X-ray crystal 3D model */}
        {visualMode === "3d" && (
          <div className="absolute inset-0">
            <Suspense
              fallback={
                <img
                  src="/dna-studio.jpg"
                  alt=""
                  className="h-full w-full object-cover opacity-80"
                />
              }
            >
              <RealDna3D
                mode="hero"
                interactive
                paused={paused}
                tiltZ={-0.36}
                distance={42}
                speed={0.85}
                particles
              />
            </Suspense>
          </div>
        )}

        {/* Legibility gradient at bottom/top */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "linear-gradient(180deg, rgba(4,7,13,0.72) 0%, rgba(4,7,13,0.08) 38%, rgba(4,7,13,0.18) 62%, rgba(4,7,13,0.92) 100%)",
          }}
        />

        <div className="relative z-10 flex items-center justify-between px-10 py-8">
          <div className="flex items-center gap-3">
            <BrandMark className="size-10" />
            <div>
              <div className="bm-display text-lg font-bold tracking-tight text-white">
                Bio<span className="text-[#4F8DF9]">Mind</span>
              </div>
              <div className="font-mono text-[0.65rem] uppercase tracking-[0.16em] text-[#8BB8FF]">
                Genomic Intelligence Platform
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="flex rounded-full border border-white/15 bg-black/50 p-1 backdrop-blur-md">
              <button
                type="button"
                onClick={() => setVisualMode("studio")}
                className={`cursor-pointer rounded-full px-3 py-1 font-mono text-[0.62rem] uppercase tracking-[0.1em] transition ${
                  visualMode === "studio"
                    ? "bg-[#4F8DF9] font-semibold text-[#050F21]"
                    : "text-white/75 hover:text-white"
                }`}
              >
                Studio Macro
              </button>
              <button
                type="button"
                onClick={() => setVisualMode("3d")}
                className={`cursor-pointer rounded-full px-3 py-1 font-mono text-[0.62rem] uppercase tracking-[0.1em] transition ${
                  visualMode === "3d"
                    ? "bg-[#4F8DF9] font-semibold text-[#050F21]"
                    : "text-white/75 hover:text-white"
                }`}
              >
                3D PDB:1BNA
              </button>
            </div>
            {visualMode === "3d" && (
              <button
                type="button"
                onClick={() => setPaused((p) => !p)}
                className="cursor-pointer rounded-full border border-white/15 bg-black/50 px-3 py-1.5 font-mono text-[0.62rem] uppercase tracking-[0.1em] text-white/80 backdrop-blur-md transition hover:border-[#22D3EE]/50 hover:text-white"
              >
                {paused ? "Play" : "Pause"}
              </button>
            )}
          </div>
        </div>

        <div className="relative z-10 max-w-xl px-10 pb-10">
          {visualMode === "3d" && (
            <p className="mb-3 inline-flex items-center gap-2 rounded-full border border-[#4F8DF9]/40 bg-black/55 px-3 py-1 font-mono text-[0.64rem] uppercase tracking-[0.12em] text-[#8BB8FF] backdrop-blur-md">
              Drag to rotate real B-DNA crystal structure (486 atoms · CPK colors)
            </p>
          )}
          <h1 className="bm-display text-4xl font-bold leading-[1.06] tracking-[-0.03em] text-white xl:text-5xl">
            Decode DNA sequences with verifiable evidence.
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-[#C2D1E3] xl:text-base">
            Assembly-validated variants, DNABERT-2 sequence analysis, and source-attributed
            literature synthesis inside one spatial workspace.
          </p>

          <div className="mt-6 grid grid-cols-3 gap-3">
            {[
              { label: "Assemblies", value: "GRCh37 / 38", note: "Explicit required" },
              { label: "Retrieval", value: "Dense + FTS", note: "RRF & Reranker" },
              { label: "Model Stack", value: "DNABERT-2", note: "Qwen3-0.6B" },
            ].map((stat) => (
              <div
                key={stat.label}
                className="rounded-xl border border-white/12 bg-black/50 p-3 backdrop-blur-md"
              >
                <div className="font-mono text-[0.6rem] uppercase tracking-[0.12em] text-[#8FA4BE]">
                  {stat.label}
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-white">{stat.value}</div>
                <div className="mt-0.5 text-[0.68rem] text-[#FBBF24]">{stat.note}</div>
              </div>
            ))}
          </div>
        </div>
      </aside>

      {/* Right: Auth Surface */}
      <main className="relative flex flex-col justify-between px-5 py-8 sm:px-10 lg:col-span-5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5 lg:hidden">
            <BrandMark className="size-9" />
            <span className="bm-display text-lg font-bold tracking-tight text-ink">
              Bio<span className="text-brand">Mind</span>
            </span>
          </div>
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </div>

        <div className="mx-auto my-8 w-full max-w-md">
          <div className="bm-card-glow overflow-hidden rounded-3xl">
            <div className="bm-accent-rule w-full" aria-hidden="true" />
            <div className="p-7 sm:p-8">
              <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-brand-ink">
                Workspace Access
              </p>
              <h2 className="bm-display mt-1.5 text-2xl font-bold tracking-tight text-ink">
                {mode === "signin" ? "Welcome back" : "Create research account"}
              </h2>
              <p className="mt-1.5 text-sm text-ink-muted">
                Sign in to manage runs, team projects, and your private literature library.
              </p>

              <div className="mt-6 grid grid-cols-2 rounded-xl border border-line bg-surface-muted p-1">
                <button
                  type="button"
                  onClick={() => {
                    setMode("signin");
                    setError(null);
                    setNotice(null);
                  }}
                  className={`cursor-pointer rounded-lg py-2 text-sm font-medium transition ${
                    mode === "signin"
                      ? "bg-surface text-ink shadow-xs ring-1 ring-line"
                      : "text-ink-muted hover:text-ink"
                  }`}
                >
                  Sign in
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode("signup");
                    setError(null);
                    setNotice(null);
                  }}
                  className={`cursor-pointer rounded-lg py-2 text-sm font-medium transition ${
                    mode === "signup"
                      ? "bg-surface text-ink shadow-xs ring-1 ring-line"
                      : "text-ink-muted hover:text-ink"
                  }`}
                >
                  Create account
                </button>
              </div>

              {error && (
                <div
                  role="alert"
                  className="mt-4 flex items-start gap-2 rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger"
                >
                  <span aria-hidden="true" className="font-bold">!</span>
                  <span>{error}</span>
                </div>
              )}
              {notice && (
                <div
                  role="status"
                  className="mt-4 flex items-start gap-2 rounded-lg border border-verified-border bg-verified-soft p-3 text-sm text-verified"
                >
                  <span aria-hidden="true" className="font-bold">✓</span>
                  <span>{notice}</span>
                </div>
              )}

              <form onSubmit={handleSubmit} className="mt-5 space-y-4">
                {mode === "signup" && (
                  <div className="space-y-1.5">
                    <label htmlFor="auth-name" className="block text-sm font-medium text-ink">
                      Your name
                    </label>
                    <input
                      id="auth-name"
                      type="text"
                      autoComplete="name"
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      placeholder="Dr. Aisha Khan"
                      className="bm-input"
                    />
                  </div>
                )}

                <div className="space-y-1.5">
                  <label htmlFor="auth-email" className="block text-sm font-medium text-ink">
                    Email
                  </label>
                  <input
                    id="auth-email"
                    type="email"
                    autoComplete="email"
                    autoCapitalize="none"
                    spellCheck={false}
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="researcher@institution.edu"
                    className="bm-input"
                  />
                </div>

                <div className="space-y-1.5">
                  <label htmlFor="auth-password" className="block text-sm font-medium text-ink">
                    Password
                  </label>
                  <input
                    id="auth-password"
                    type="password"
                    autoComplete={mode === "signin" ? "current-password" : "new-password"}
                    required
                    minLength={6}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="bm-input"
                  />
                </div>

                <button
                  type="submit"
                  disabled={busy}
                  className="bm-btn-primary mt-2 min-h-11 w-full cursor-pointer rounded-xl py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {busy ? "Please wait…" : mode === "signin" ? "Sign in to BioMind" : "Create account"}
                </button>
              </form>
            </div>
          </div>
        </div>

        <p className="text-center font-mono text-[0.66rem] uppercase tracking-[0.1em] text-ink-muted">
          Research-support platform only · Not a clinical diagnostic tool
        </p>
      </main>
    </div>
  );
}
