import { useState } from "react";
import { supabase } from "../supabase";
import { BrandMark } from "./BrandMark";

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
    <div className="bm-grid-backdrop flex min-h-dvh flex-col bg-canvas">
      <div className="bm-accent-rule w-full" aria-hidden="true" />
      <div className="flex flex-1 items-center justify-center px-4 py-12">
        <div
          className="bm-card w-full max-w-md rounded-2xl p-8"
          style={{ boxShadow: "var(--shadow-elevated)" }}
        >
          <div className="mb-7">
            <div className="flex items-center gap-3">
              <BrandMark className="size-10" />
              <div>
                <h1 className="text-xl font-bold tracking-tight text-ink">BioMind</h1>
                <p className="font-mono text-[0.7rem] font-medium uppercase tracking-[0.12em] text-bio-ink">
                  Genomic Research Platform
                </p>
              </div>
            </div>
            <p className="bm-serif-display mt-5 text-[1.0625rem] leading-snug text-ink-secondary">
              Evidence-backed sequence and variant analysis for research teams and independent labs.
            </p>
            <p className="mt-1.5 text-sm text-ink-muted">
              Sign in to save your research, collaborate in team projects, and upload your own papers.
            </p>
          </div>

          <div className="mb-6 grid grid-cols-2 rounded-lg border border-line-subtle bg-surface-muted p-1">
            <button
              type="button"
              onClick={() => {
                setMode("signin");
                setError(null);
                setNotice(null);
              }}
              className={`rounded-md py-2 text-sm font-medium transition ${
                mode === "signin"
                  ? "border border-line-subtle bg-surface text-ink shadow-xs"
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
              className={`rounded-md py-2 text-sm font-medium transition ${
                mode === "signup"
                  ? "border border-line-subtle bg-surface text-ink shadow-xs"
                  : "text-ink-muted hover:text-ink"
              }`}
            >
              Create account
            </button>
          </div>

          {error && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2 rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger"
            >
              <span aria-hidden="true" className="mt-0.5 font-semibold">
                !
              </span>
              <span>{error}</span>
            </div>
          )}
          {notice && (
            <div
              role="status"
              className="mb-4 flex items-start gap-2 rounded-lg border border-verified-border bg-verified-soft p-3 text-sm text-verified"
            >
              <span aria-hidden="true" className="mt-0.5 font-semibold">
                ✓
              </span>
              <span>{notice}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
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
                  className="w-full rounded-lg border border-line-input bg-surface px-3.5 py-2.5 text-base text-ink transition hover:border-line-input-hover"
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
                placeholder="you@example.com"
                className="w-full rounded-lg border border-line-input bg-surface px-3.5 py-2.5 text-base text-ink transition hover:border-line-input-hover"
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
                className="w-full rounded-lg border border-line-input bg-surface px-3.5 py-2.5 text-base text-ink transition hover:border-line-input-hover"
              />
            </div>

            <button
              type="submit"
              disabled={busy}
              className="bm-btn-primary mt-1 min-h-11 w-full rounded-lg py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
            >
              {busy ? "Please wait…" : mode === "signin" ? "Sign in" : "Create account"}
            </button>
          </form>

          <p className="mt-6 border-t border-line-subtle pt-4 text-center text-xs text-ink-muted">
            Research-support platform only — not a clinical diagnostic tool.
          </p>
        </div>
      </div>
    </div>
  );
}
