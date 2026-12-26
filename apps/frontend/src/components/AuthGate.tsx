import { useState } from "react";
import { supabase } from "../supabase";
import { BrandMark } from "./BrandMark";
import { DnaHelixCanvas } from "./DnaHelixCanvas";
import { ThemeToggle } from "./ThemeToggle";

export function AuthGate() {
  const [mode, setMode] = useState<"signin" | "signup">("signin");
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
      {/* Left cinematic 3D DNA showcase */}
      <aside className="relative hidden overflow-hidden bg-[#050911] text-[#EDF3FB] lg:col-span-7 lg:flex lg:flex-col lg:justify-between">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            backgroundImage:
              "radial-gradient(ellipse 60% 55% at 45% 48%, rgba(34,211,238,0.18), transparent 65%), radial-gradient(ellipse 45% 40% at 85% 20%, rgba(129,140,248,0.14), transparent 65%), radial-gradient(ellipse 45% 45% at 18% 85%, rgba(52,211,153,0.12), transparent 65%)",
          }}
        />
        <div className="bm-grid-bg pointer-events-none absolute inset-0 opacity-40" aria-hidden="true" />
        <div className="pointer-events-none absolute inset-0">
          <DnaHelixCanvas variant="hero" tilt={-0.24} pairs={28} speed={0.78} paused={paused} />
        </div>

        <div className="relative z-10 flex items-center justify-between px-10 py-8">
          <div className="flex items-center gap-3">
            <BrandMark className="size-10" />
            <div>
              <div className="bm-display text-lg font-bold tracking-tight text-white">
                Bio<span className="text-[#22D3EE]">Mind</span>
              </div>
              <div className="font-mono text-[0.65rem] uppercase tracking-[0.16em] text-[#67E8F9]">
                Genomic Intelligence Platform
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setPaused((p) => !p)}
            className="cursor-pointer rounded-full border border-white/15 bg-white/5 px-3 py-1 font-mono text-[0.65rem] uppercase tracking-[0.1em] text-white/75 backdrop-blur-md transition hover:border-[#22D3EE]/50 hover:text-white"
          >
            {paused ? "Play helix" : "Pause helix"}
          </button>
        </div>

        <div className="relative z-10 max-w-xl px-10 pb-12">
          <div className="inline-flex items-center gap-2 rounded-full border border-[#34D399]/35 bg-[#06201A]/70 px-3 py-1 font-mono text-[0.68rem] uppercase tracking-[0.12em] text-[#6EE7B7] backdrop-blur-md">
            <span className="size-1.5 rounded-full bg-[#34D399]" aria-hidden="true" />
            Source-Attributed Research Engine
          </div>
          <h1 className="bm-display mt-5 text-4xl font-bold leading-[1.08] tracking-[-0.03em] text-white xl:text-5xl">
            Decode DNA sequences with verifiable evidence.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-[#B5C5D9] xl:text-base">
            Combine sequence analysis, explicit assembly-validated variants, and hybrid scientific
            literature retrieval inside one collaborative lab workspace.
          </p>

          <div className="mt-8 grid grid-cols-3 gap-3">
            {[
              { label: "Assemblies", value: "GRCh37 / 38", note: "Explicit required" },
              { label: "Retrieval", value: "Dense + FTS", note: "RRF & Reranker" },
              { label: "Model Stack", value: "DNABERT-2", note: "Qwen3-0.6B" },
            ].map((stat) => (
              <div
                key={stat.label}
                className="rounded-xl border border-white/12 bg-[#08101D]/75 p-3.5 backdrop-blur-md"
              >
                <div className="font-mono text-[0.62rem] uppercase tracking-[0.12em] text-[#8297B2]">
                  {stat.label}
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-white">{stat.value}</div>
                <div className="mt-0.5 text-[0.7rem] text-[#67E8F9]">{stat.note}</div>
              </div>
            ))}
          </div>
        </div>
      </aside>

      {/* Right auth surface */}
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
          <div className="bm-card-glow overflow-hidden rounded-2xl">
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

        <p className="text-center font-mono text-[0.68rem] uppercase tracking-[0.1em] text-ink-muted">
          Research-support platform only · Not a clinical diagnostic tool
        </p>
      </main>
    </div>
  );
}
