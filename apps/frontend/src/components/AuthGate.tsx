import { useState } from "react";
import { supabase } from "../supabase";
import { ThemeToggle } from "./ThemeToggle";

export function AuthGate() {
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
        className="bm-ambient-drift pointer-events-none fixed inset-0 h-full w-full object-cover opacity-75"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0"
        style={{
          background:
            "radial-gradient(ellipse 75% 70% at 50% 45%, rgba(7,8,11,0.18) 0%, rgba(7,8,11,0.68) 72%, rgba(7,8,11,0.92) 100%)",
        }}
      />

      {/* Minimal top edge controls — real DNA + frameless BioMind wordmark */}
      <header className="relative z-10 flex items-center justify-between px-6 py-6 sm:px-10">
        <div className="flex items-center gap-3">
          <span className="relative block h-8 w-12 overflow-hidden rounded-[7px] border border-white/25 bg-[#07080B] shadow-md">
            <img src="/dna-studio.jpg" alt="" aria-hidden="true" className="h-full w-full object-cover" />
          </span>
          <div className="bm-display text-xl font-bold tracking-[-0.03em] text-white">
            Bio<span className="font-light text-white/65">Mind</span>
          </div>
        </div>
        <ThemeToggle />
      </header>

      {/* Centered floating smoked-glass auth card over full-screen DNA */}
      <main className="relative z-10 mx-auto my-6 w-full max-w-md px-5">
        <div className="overflow-hidden rounded-3xl border border-white/15 bg-[#0C0E13]/76 shadow-2xl backdrop-blur-2xl">
          <div
            aria-hidden="true"
            className="h-px w-full"
            style={{
              background:
                "linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.65) 50%, transparent 100%)",
            }}
          />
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

      <footer className="relative z-10 px-6 pb-6 text-center font-mono text-[0.65rem] uppercase tracking-[0.12em] text-white/45">
        Research-support platform only · Not a clinical diagnostic tool
      </footer>
    </div>
  );
}
