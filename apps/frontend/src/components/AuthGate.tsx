import { useState } from "react";
import { supabase } from "../supabase";
import { ThemeToggle } from "./ThemeToggle";

export function AuthGate() {
  const [showAuth, setShowAuth] = useState(false);
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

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
    <div className="relative flex min-h-dvh flex-col justify-between overflow-hidden bg-[#07080B]">
      {/* Full-screen colorless translucent darkfield DNA background */}
      <img
        src="/dna-studio.jpg"
        alt=""
        aria-hidden="true"
        className="bm-ambient-drift pointer-events-none fixed inset-0 h-full w-full object-cover opacity-85"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0"
        style={{
          background:
            "radial-gradient(ellipse 78% 72% at 50% 48%, rgba(7,8,11,0.08) 0%, rgba(7,8,11,0.58) 76%, rgba(7,8,11,0.90) 100%)",
        }}
      />

      {/* Minimal top edge controls */}
      <header className="relative z-10 flex items-center justify-between gap-3 px-5 pt-[max(1.25rem,env(safe-area-inset-top))] sm:px-10 sm:py-6">
        {showAuth ? (
          <button
            type="button"
            onClick={() => {
              setShowAuth(false);
              setError(null);
            }}
            className="bm-liquid-glass inline-flex h-9 cursor-pointer items-center gap-2 rounded-full px-3.5 text-xs font-medium text-white/90 transition hover:text-white"
          >
            <span className="relative z-10" aria-hidden="true">←</span>
            <span className="relative z-10">Back</span>
          </button>
        ) : (
          <div className="flex items-center gap-3">
            <span className="relative block h-8 w-12 overflow-hidden rounded-[7px] border border-white/25 bg-[#07080B] shadow-md">
              <img src="/dna-studio.jpg" alt="" aria-hidden="true" className="h-full w-full object-cover" />
            </span>
            <div className="bm-display text-xl font-bold tracking-[-0.03em] text-white">
              Bio<span className="font-light text-white/65">Mind</span>
            </div>
          </div>
        )}

        <div className="flex items-center gap-2.5">
          {!showAuth && (
            <button
              type="button"
              onClick={() => {
                setMode("signin");
                setShowAuth(true);
              }}
              className="bm-liquid-glass inline-flex h-9 cursor-pointer items-center rounded-full px-4 text-xs font-medium text-white transition hover:brightness-110"
            >
              <span className="relative z-10">Sign in</span>
            </button>
          )}
          <ThemeToggle />
        </div>
      </header>

      {/* Landing View (unobstructed DNA) OR Sign In / Sign Up Liquid Glass Window */}
      {!showAuth ? (
        <main className="bm-animate-in relative z-10 mx-auto mt-auto flex w-full max-w-3xl flex-col items-center px-5 pb-10 text-center sm:px-8 sm:pb-14">
          <h1
            className="bm-display font-bold tracking-[-0.04em] text-white"
            style={{
              fontSize: "clamp(2.6rem, 6vw, 4.75rem)",
              textShadow: "0 10px 44px rgba(0,0,0,0.85)",
            }}
          >
            Bio<span className="font-light text-white/70">Mind</span>
          </h1>
          <p className="mt-2 font-mono text-[0.72rem] uppercase tracking-[0.2em] text-white/70 sm:text-xs">
            Genomic Research Intelligence
          </p>
          <p className="mt-4 max-w-xl text-sm leading-relaxed text-white/65 sm:text-base">
            Evidence-backed DNA sequence, variant, and literature synthesis for research teams.
          </p>

          <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => {
                setMode("signin");
                setShowAuth(true);
              }}
              className="min-h-11 cursor-pointer rounded-full bg-white px-7 py-2.5 text-sm font-semibold text-[#0A0C10] shadow-xl transition hover:bg-white/90"
            >
              Enter Workspace →
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("signup");
                setShowAuth(true);
              }}
              className="bm-liquid-glass min-h-11 cursor-pointer rounded-full px-6 py-2.5 text-sm font-medium text-white transition hover:brightness-110"
            >
              <span className="relative z-10">Create account</span>
            </button>
          </div>
        </main>
      ) : (
        <main className="bm-animate-in relative z-10 mx-auto my-6 w-full max-w-md px-5">
          <div className="bm-liquid-popover overflow-hidden rounded-3xl">
            <div className="p-7 sm:p-8">
              <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.16em] text-white/55">
                Workspace Access
              </p>
              <h1 className="bm-display mt-1.5 text-2xl font-bold tracking-tight text-white">
                {mode === "signin" ? "Welcome back" : "Create research account"}
              </h1>
              <p className="mt-1.5 text-sm text-white/60">
                Evidence-backed sequence and variant analysis for research teams and independent labs.
              </p>

              <div className="mt-6 grid grid-cols-2 rounded-xl border border-white/12 bg-white/5 p-1">
                <button
                  type="button"
                  onClick={() => {
                    setMode("signin");
                    setError(null);
                    setNotice(null);
                  }}
                  className={`cursor-pointer rounded-lg py-2 text-sm font-medium transition ${
                    mode === "signin"
                      ? "bg-white text-[#0A0C10] shadow-xs"
                      : "text-white/65 hover:text-white"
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
                      ? "bg-white text-[#0A0C10] shadow-xs"
                      : "text-white/65 hover:text-white"
                  }`}
                >
                  Create account
                </button>
              </div>

              {error && (
                <div
                  role="alert"
                  className="mt-4 flex items-start gap-2 rounded-lg border border-rose-400/35 bg-rose-500/12 p-3 text-sm text-rose-200"
                >
                  <span aria-hidden="true" className="font-bold">!</span>
                  <span>{error}</span>
                </div>
              )}
              {notice && (
                <div
                  role="status"
                  className="mt-4 flex items-start gap-2 rounded-lg border border-emerald-400/35 bg-emerald-500/12 p-3 text-sm text-emerald-200"
                >
                  <span aria-hidden="true" className="font-bold">✓</span>
                  <span>{notice}</span>
                </div>
              )}

              <form onSubmit={handleSubmit} className="mt-5 space-y-4">
                {mode === "signup" && (
                  <div className="space-y-1.5">
                    <label htmlFor="auth-name" className="block text-sm font-medium text-white/85">
                      Your name
                    </label>
                    <input
                      id="auth-name"
                      type="text"
                      autoComplete="name"
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      placeholder="Dr. Aisha Khan"
                      className="w-full rounded-xl border border-white/20 bg-white/6 px-3.5 py-2.5 text-sm text-white placeholder:text-white/35 focus:border-white/60 focus:outline-none"
                    />
                  </div>
                )}

                <div className="space-y-1.5">
                  <label htmlFor="auth-email" className="block text-sm font-medium text-white/85">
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
                    className="w-full rounded-xl border border-white/20 bg-white/6 px-3.5 py-2.5 text-sm text-white placeholder:text-white/35 focus:border-white/60 focus:outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label htmlFor="auth-password" className="block text-sm font-medium text-white/85">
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
                    className="w-full rounded-xl border border-white/20 bg-white/6 px-3.5 py-2.5 text-sm text-white placeholder:text-white/35 focus:border-white/60 focus:outline-none"
                  />
                </div>

                <button
                  type="submit"
                  disabled={busy}
                  className="mt-2 min-h-11 w-full cursor-pointer rounded-xl bg-white py-2.5 text-sm font-semibold text-[#0A0C10] shadow-lg transition hover:bg-white/90 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {busy ? "Please wait…" : mode === "signin" ? "Sign in to BioMind" : "Create account"}
                </button>
              </form>
            </div>
          </div>
        </main>
      )}

      <footer className="relative z-10 px-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] text-center font-mono text-[0.65rem] uppercase tracking-[0.12em] text-white/45 sm:px-6 sm:pb-6">
        Research-support platform only · Not a clinical diagnostic tool
      </footer>
    </div>
  );
}
