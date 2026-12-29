import { useState } from "react";
import { supabase } from "../supabase";
import { ThemeToggle } from "./ThemeToggle";

interface AuthGateProps {
  lockedEmail?: string;
  initialMode?: "signin" | "signup";
  initialShowAuth?: boolean;
  inviteContext?: {
    projectName: string;
    role: "editor" | "viewer";
  } | null;
  onBackFromInvite?: () => void;
}

export function AuthGate({
  lockedEmail,
  initialMode = "signin",
  initialShowAuth = false,
  inviteContext = null,
  onBackFromInvite,
}: AuthGateProps = {}) {
  const [showAuth, setShowAuth] = useState(initialShowAuth || Boolean(inviteContext));
  const [mode, setMode] = useState<"signin" | "signup">(initialMode);
  const [email, setEmail] = useState(lockedEmail ?? "");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const effectiveEmail = (lockedEmail ?? email).trim();

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!supabase) {
      setError("Supabase login is not configured yet.");
      return;
    }
    if (!effectiveEmail || !password) {
      setError("Please enter both your email and password.");
      return;
    }

    setBusy(true);
    try {
      if (mode === "signin") {
        const { error: err } = await supabase.auth.signInWithPassword({
          email: effectiveEmail,
          password,
        });
        if (err) throw err;
      } else {
        const { data, error: err } = await supabase.auth.signUp({
          email: effectiveEmail,
          password,
          options: {
            emailRedirectTo: window.location.href,
            data: { display_name: displayName.trim() || effectiveEmail.split("@")[0] },
          },
        });
        if (err) throw err;
        if (!data.session) {
          setNotice(
            inviteContext
              ? "Account created! Check your email to confirm your address, then return to this invite link to join the project."
              : "Account created! Please check your email to confirm, then sign in.",
          );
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
    <div className="relative flex min-h-dvh flex-col justify-between overflow-hidden bg-canvas text-ink transition-colors duration-300">
      {/* Full-screen colorless translucent DNA background — adapts to Light & Dark mode */}
      <img
        src="/dna-studio.jpg"
        alt=""
        aria-hidden="true"
        className="bm-ambient-drift pointer-events-none fixed inset-0 h-full w-full object-cover"
        style={{ opacity: "var(--bm-ambient-img-opacity)" }}
      />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0"
        style={{ background: "var(--bm-ambient-scrim)" }}
      />

      {/* Minimal top edge controls (duplicate Sign in button removed — Enter Workspace opens it) */}
      <header className="relative z-10 flex items-center justify-between gap-3 px-5 pt-[max(1.25rem,env(safe-area-inset-top))] sm:px-10 sm:py-6">
        {showAuth ? (
          <button
            type="button"
            onClick={() => {
              if (inviteContext && onBackFromInvite) {
                onBackFromInvite();
                return;
              }
              setShowAuth(false);
              setError(null);
            }}
            className="bm-liquid-glass inline-flex h-9 cursor-pointer items-center gap-2 rounded-full px-3.5 text-xs font-medium text-ink transition hover:brightness-110"
          >
            <span className="relative z-10" aria-hidden="true">←</span>
            <span className="relative z-10">Back</span>
          </button>
        ) : (
          <div className="flex items-center gap-3">
            <span className="relative block h-8 w-12 overflow-hidden rounded-[7px] border border-line bg-[#07080B] shadow-md">
              <img src="/dna-studio.jpg" alt="" aria-hidden="true" className="h-full w-full object-cover" />
            </span>
            <div className="bm-display text-xl font-bold tracking-[-0.03em] text-ink">
              Bio<span className="font-light text-ink-muted">Mind</span>
            </div>
          </div>
        )}

        <ThemeToggle />
      </header>

      {/* Landing View (unobstructed DNA) OR Sign In / Sign Up Liquid Glass Window */}
      {!showAuth ? (
        <main className="bm-animate-in relative z-10 mx-auto mt-auto flex w-full max-w-3xl flex-col items-center px-5 pb-10 text-center sm:px-8 sm:pb-14">
          <h1
            className="bm-display font-bold tracking-[-0.04em] text-ink"
            style={{ fontSize: "clamp(2.6rem, 6vw, 4.75rem)" }}
          >
            Bio<span className="font-light text-ink-muted">Mind</span>
          </h1>
          <p className="mt-2 font-mono text-[0.72rem] uppercase tracking-[0.2em] text-ink-secondary sm:text-xs">
            Genomic Research Intelligence
          </p>
          <p className="mt-4 max-w-xl text-sm leading-relaxed text-ink-muted sm:text-base">
            Evidence-backed DNA sequence, variant, and literature synthesis for research teams.
          </p>

          <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => {
                setMode("signin");
                setShowAuth(true);
              }}
              className="bm-btn-primary min-h-11 cursor-pointer rounded-full px-7 py-2.5 text-sm font-semibold"
            >
              Enter Workspace →
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("signup");
                setShowAuth(true);
              }}
              className="bm-liquid-glass min-h-11 cursor-pointer rounded-full px-6 py-2.5 text-sm font-medium text-ink transition hover:brightness-110"
            >
              <span className="relative z-10">Create account</span>
            </button>
          </div>
        </main>
      ) : (
        <main className="bm-animate-in relative z-10 mx-auto my-6 w-full max-w-md px-5">
          <div className="bm-liquid-popover overflow-hidden rounded-3xl">
            <div className="p-7 sm:p-8">
              <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.16em] text-ink-muted">
                {inviteContext ? "Project Invitation" : "Workspace Access"}
              </p>
              <h1 className="bm-display mt-1.5 text-2xl font-bold tracking-tight text-ink">
                {inviteContext
                  ? `Join "${inviteContext.projectName}"`
                  : mode === "signin"
                    ? "Welcome back"
                    : "Create research account"}
              </h1>
              <p className="mt-1.5 text-sm text-ink-muted">
                {inviteContext
                  ? `You're invited as an ${inviteContext.role}. Sign in with this email if you already have an account, or create one below to join.`
                  : "Evidence-backed sequence and variant analysis for research teams and independent labs."}
              </p>

              <div className="mt-6 grid grid-cols-2 rounded-xl border border-line bg-surface-muted/70 p-1">
                <button
                  type="button"
                  onClick={() => {
                    setMode("signin");
                    setError(null);
                    setNotice(null);
                  }}
                  className={`cursor-pointer rounded-lg py-2 text-sm font-medium transition ${
                    mode === "signin"
                      ? "bg-brand text-brand-ink-on shadow-xs"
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
                      ? "bg-brand text-brand-ink-on shadow-xs"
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
                    {lockedEmail ? "Invited email (locked)" : "Email"}
                  </label>
                  <input
                    id="auth-email"
                    type="email"
                    autoComplete="email"
                    autoCapitalize="none"
                    spellCheck={false}
                    required
                    readOnly={Boolean(lockedEmail)}
                    value={lockedEmail ?? email}
                    onChange={(e) => {
                      if (!lockedEmail) setEmail(e.target.value);
                    }}
                    placeholder="researcher@institution.edu"
                    className={`bm-input ${lockedEmail ? "cursor-not-allowed opacity-80" : ""}`}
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
                  {busy
                    ? "Please wait…"
                    : inviteContext
                      ? mode === "signin"
                        ? "Sign in & continue to invite"
                        : "Create account & join"
                      : mode === "signin"
                        ? "Sign in to BioMind"
                        : "Create account"}
                </button>
              </form>
            </div>
          </div>
        </main>
      )}

      <footer className="relative z-10 px-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] text-center font-mono text-[0.65rem] uppercase tracking-[0.12em] text-ink-muted sm:px-6 sm:pb-6">
        Research-support platform only · Not a clinical diagnostic tool
      </footer>
    </div>
  );
}
