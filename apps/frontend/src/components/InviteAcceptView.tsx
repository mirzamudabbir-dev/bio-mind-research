import { useEffect, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import { acceptInvite, fetchInvitePreview, type InvitePreview } from "../api";
import { supabase } from "../supabase";
import { AuthGate } from "./AuthGate";
import { DnaCardLoader } from "./DnaCardLoader";
import { ThemeToggle } from "./ThemeToggle";

interface InviteAcceptViewProps {
  token: string;
  session: Session | null;
  onExit: (joined?: boolean) => void;
}

export function InviteAcceptView({ token, session, onExit }: InviteAcceptViewProps) {
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [accepting, setAccepting] = useState(false);
  const [acceptedProject, setAcceptedProject] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchInvitePreview(token)
      .then((data) => {
        if (!cancelled) setPreview(data);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : "This invite link is invalid, expired, or has already been used.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const handleAccept = async () => {
    setError(null);
    setAccepting(true);
    try {
      const res = await acceptInvite(token);
      setAcceptedProject(res.project_name);
      window.setTimeout(() => onExit(true), 900);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not accept invitation.");
    } finally {
      setAccepting(false);
    }
  };

  if (loading) {
    return (
      <div className="relative flex min-h-dvh items-center justify-center bg-canvas p-5 text-ink">
        <div className="bm-card w-full max-w-md rounded-3xl p-6">
          <DnaCardLoader label="Verifying invite link…" sublabel="Checking single-use token" />
        </div>
      </div>
    );
  }

  if (!preview && error) {
    return (
      <div className="relative flex min-h-dvh flex-col justify-between bg-canvas p-5 text-ink">
        <header className="flex items-center justify-end">
          <ThemeToggle />
        </header>
        <main className="mx-auto w-full max-w-md">
          <div className="bm-liquid-popover rounded-3xl p-7 text-center">
            <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.16em] text-danger">
              Invitation Unavailable
            </p>
            <h1 className="bm-display mt-2 text-2xl font-bold text-ink">Invite link not valid</h1>
            <p className="mt-2 text-sm text-ink-muted">{error}</p>
            <button
              type="button"
              onClick={() => onExit(false)}
              className="bm-btn-primary mt-6 min-h-11 w-full cursor-pointer rounded-xl px-5 py-2.5 text-sm font-semibold"
            >
              Go to BioMind
            </button>
          </div>
        </main>
        <div />
      </div>
    );
  }

  // Signed-out users sign up or sign in directly from the invite link with the invited email locked.
  if (!session && preview) {
    return (
      <AuthGate
        lockedEmail={preview.invited_email}
        initialMode="signup"
        initialShowAuth={true}
        inviteContext={{ projectName: preview.project_name, role: preview.role }}
        onBackFromInvite={() => onExit(false)}
      />
    );
  }

  const signedInEmail = (session?.user.email ?? "").trim().toLowerCase();
  const invitedEmail = (preview?.invited_email ?? "").trim().toLowerCase();
  const emailMatches = Boolean(signedInEmail && invitedEmail && signedInEmail === invitedEmail);
  const formattedExpiry = preview?.expires_at
    ? new Date(preview.expires_at).toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : null;

  return (
    <div className="relative flex min-h-dvh flex-col justify-between overflow-hidden bg-canvas text-ink">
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

      <header className="relative z-10 flex items-center justify-between px-5 pt-[max(1.25rem,env(safe-area-inset-top))] sm:px-10 sm:py-6">
        <button
          type="button"
          onClick={() => onExit(false)}
          className="bm-liquid-glass inline-flex h-9 cursor-pointer items-center gap-2 rounded-full px-3.5 text-xs font-medium text-ink transition hover:brightness-110"
        >
          <span className="relative z-10" aria-hidden="true">←</span>
          <span className="relative z-10">Back to BioMind</span>
        </button>
        <ThemeToggle />
      </header>

      <main className="bm-animate-in relative z-10 mx-auto my-6 w-full max-w-md px-5">
        <div className="bm-liquid-popover rounded-3xl p-7 sm:p-8">
          <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.16em] text-ink-muted">
            Single-Use Project Invite
          </p>
          <h1 className="bm-display mt-1.5 text-2xl font-bold tracking-tight text-ink">
            {acceptedProject ? `Joined "${acceptedProject}"` : `Join "${preview?.project_name}"`}
          </h1>
          <p className="mt-2 text-sm text-ink-secondary">
            Role:{" "}
            <span className="rounded-md border border-line bg-surface-subtle px-2 py-0.5 font-mono text-xs font-semibold uppercase text-ink">
              {preview?.role}
            </span>
          </p>
          {formattedExpiry && !acceptedProject && (
            <p className="mt-1.5 font-mono text-[0.7rem] text-ink-muted">
              Link expires {formattedExpiry}
            </p>
          )}

          {acceptedProject ? (
            <div
              role="status"
              className="mt-5 rounded-xl border border-verified-border bg-verified-soft p-4 text-sm text-verified"
            >
              ✓ Invitation accepted! Opening your Projects workspace…
            </div>
          ) : !emailMatches ? (
            <div className="mt-5 space-y-4">
              <div
                role="alert"
                className="rounded-xl border border-danger-border bg-danger-soft p-4 text-sm text-danger"
              >
                This invite link is locked to <strong>{preview?.invited_email}</strong>, but you are
                currently signed in as <strong>{session?.user.email}</strong>.
              </div>
              <button
                type="button"
                onClick={() => supabase?.auth.signOut()}
                className="bm-btn-primary min-h-11 w-full cursor-pointer rounded-xl px-4 py-2.5 text-sm font-semibold"
              >
                Sign out &amp; switch account
              </button>
            </div>
          ) : (
            <div className="mt-5 space-y-4">
              <p className="text-sm text-ink-muted">
                Signed in as <strong className="text-ink">{session?.user.email}</strong>. Accepting
                this invite immediately activates your access and consumes the link.
              </p>
              {error && (
                <div
                  role="alert"
                  className="rounded-xl border border-danger-border bg-danger-soft p-3 text-sm text-danger"
                >
                  {error}
                </div>
              )}
              <button
                type="button"
                disabled={accepting}
                onClick={handleAccept}
                className="bm-btn-primary min-h-11 w-full cursor-pointer rounded-xl px-4 py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
              >
                {accepting ? "Accepting…" : `Accept & Join "${preview?.project_name}"`}
              </button>
            </div>
          )}
        </div>
      </main>

      <footer className="relative z-10 px-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] text-center font-mono text-[0.65rem] uppercase tracking-[0.12em] text-ink-muted sm:px-6 sm:pb-6">
        Research-support platform only · Not a clinical diagnostic tool
      </footer>
    </div>
  );
}
