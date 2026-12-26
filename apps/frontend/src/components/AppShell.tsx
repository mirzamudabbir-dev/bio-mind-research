import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { NavPage } from "../types";
import type { UserProfile } from "../api";
import { BrandMark } from "./BrandMark";
import { ThemeToggle } from "./ThemeToggle";

const RealDna3D = lazy(() =>
  import("./RealDna3D").then((m) => ({ default: m.RealDna3D })),
);

const AMBIENT_KEY = "biomind-ambient-dna";

interface AppShellProps {
  page: NavPage;
  reportReturnPage: Exclude<NavPage, "report">;
  onNavigate: (page: NavPage) => void;
  counts: {
    history: number;
    projects: number;
    documents: number | null;
  };
  activeJobStatus?: string | null;
  profile: UserProfile | null;
  userEmail?: string | null;
  onSaveProfile: (name: string, institution: string) => Promise<void>;
  onSignOut: () => void;
  onReplayIntro: () => void;
  onOpenPalette: () => void;
  hasActiveReport: boolean;
  children: React.ReactNode;
}

const DOCK_ITEMS: Array<{
  id: Exclude<NavPage, "report">;
  label: string;
  icon: (cls: string) => React.ReactNode;
}> = [
  {
    id: "overview",
    label: "Overview",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.85" aria-hidden="true">
        <rect x="3" y="3" width="7" height="7" rx="1.75" />
        <rect x="14" y="3" width="7" height="7" rx="1.75" />
        <rect x="3" y="14" width="7" height="7" rx="1.75" />
        <rect x="14" y="14" width="7" height="7" rx="1.75" />
      </svg>
    ),
  },
  {
    id: "research",
    label: "Workbench",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.85" aria-hidden="true">
        <path strokeLinecap="round" d="M6 3c0 5 12 5 12 10s-12 5-12 8M18 3c0 5-12 5-12 10s12 5 12 8" />
        <path strokeLinecap="round" d="M8 7h8M9.5 12h5M8 17h8" />
      </svg>
    ),
  },
  {
    id: "history",
    label: "Archive",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.85" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4l2.5 2.5" />
        <path strokeLinecap="round" strokeLinejoin="round" d="M3.05 11a9 9 0 1 1 .5 4m-.5-4H7m-3.95 0V7" />
      </svg>
    ),
  },
  {
    id: "projects",
    label: "Projects",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.85" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
        <circle cx="9" cy="7" r="4" />
        <path strokeLinecap="round" strokeLinejoin="round" d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
      </svg>
    ),
  },
  {
    id: "knowledge",
    label: "Library",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.85" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
        <path strokeLinecap="round" strokeLinejoin="round" d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z" />
      </svg>
    ),
  },
];

/**
 * Spatial Command Deck Shell:
 * Replaces conventional sidebars & rigid full-width top bars with:
 * 1. Minimal floating corner brand chip (top-left)
 * 2. Floating utility capsule with Cmd+K Palette & Account Popover (top-right)
 * 3. Centered floating bottom Instrument Dock (ergonomic on desktop & mobile)
 */
export function AppShell({
  page,
  reportReturnPage,
  onNavigate,
  counts,
  activeJobStatus,
  profile,
  userEmail,
  onSaveProfile,
  onSignOut,
  onReplayIntro,
  onOpenPalette,
  hasActiveReport,
  children,
}: AppShellProps) {
  const [accountOpen, setAccountOpen] = useState(false);
  const [editingProfile, setEditingProfile] = useState(false);
  const [editName, setEditName] = useState(profile?.display_name ?? "");
  const [editInst, setEditInst] = useState(profile?.institution ?? "");
  const [saving, setSaving] = useState(false);
  const [ambientDna, setAmbientDna] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(AMBIENT_KEY) !== "0";
    } catch {
      return true;
    }
  });
  const menuRef = useRef<HTMLDivElement | null>(null);

  const toggleAmbientDna = () => {
    setAmbientDna((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(AMBIENT_KEY, next ? "1" : "0");
      } catch {
        // ignore
      }
      return next;
    });
  };

  useEffect(() => {
    if (!accountOpen) return;
    const onOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setAccountOpen(false);
        setEditingProfile(false);
      }
    };
    window.addEventListener("mousedown", onOutside);
    return () => window.removeEventListener("mousedown", onOutside);
  }, [accountOpen]);

  const badgeFor = (id: Exclude<NavPage, "report">) => {
    if (id === "history" && counts.history > 0) return counts.history;
    if (id === "projects" && counts.projects > 0) return counts.projects;
    if (id === "knowledge" && counts.documents && counts.documents > 0) return counts.documents;
    return null;
  };

  const initials = (profile?.display_name || userEmail || "B")
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join("");

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSaveProfile(editName.trim(), editInst.trim());
      setEditingProfile(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="relative min-h-dvh">
      {/* Full-screen Ambient Real DNA Stage (spans every page edge-to-edge) */}
      <div
        aria-hidden="true"
        className="no-print pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-canvas"
      >
        {/* Instant photorealistic CPK DNA macro backdrop */}
        <img
          src="/dna-studio.jpg"
          alt=""
          className={`h-full w-full object-cover ${ambientDna ? "bm-ambient-drift" : ""}`}
          style={{ opacity: "var(--bm-ambient-img-opacity)" }}
        />

        {/* Live WebGL PDB:1BNA crystal structure spanning full viewport */}
        {ambientDna && (
          <div
            className="absolute inset-0"
            style={{ opacity: "var(--bm-ambient-3d-opacity)" }}
          >
            <Suspense fallback={null}>
              <RealDna3D
                mode="backdrop"
                interactive={false}
                tiltZ={-0.62}
                distance={36}
                speed={0.28}
                particles
              />
            </Suspense>
          </div>
        )}

        {/* Theme-adaptive readability scrim so cards & text remain crystal clear */}
        <div
          className="absolute inset-0"
          style={{ background: "var(--bm-ambient-scrim)" }}
        />
      </div>

      {/* Subtle hairline top C · A · G · T DNA energy ribbon */}
      <div className="bm-accent-rule no-print fixed inset-x-0 top-0 z-30" aria-hidden="true" />

      {/* Minimal Floating Top Corners — zero full-width bar clutter */}
      <div className="no-print pointer-events-none fixed inset-x-0 top-3 z-30 flex items-center justify-between px-4 sm:px-6 lg:px-8">
        {/* Corner Brand Chip */}
        <button
          type="button"
          onClick={() => onNavigate("overview")}
          className="bm-glass-panel pointer-events-auto flex cursor-pointer items-center gap-2.5 rounded-full border border-line py-1.5 pl-2 pr-3.5 shadow-lg transition hover:border-brand-soft-border"
        >
          <BrandMark className="size-7" />
          <span className="bm-display text-sm font-bold tracking-tight text-ink">
            Bio<span className="text-brand">Mind</span>
          </span>
          <span className="hidden rounded-full border border-bio-border bg-bio-soft px-2 py-0.5 font-mono text-[0.58rem] font-semibold uppercase tracking-[0.1em] text-bio-ink sm:inline">
            RUO
          </span>
        </button>

        {/* Corner Utility Capsule */}
        <div ref={menuRef} className="pointer-events-auto relative flex items-center gap-2">
          {(activeJobStatus === "queued" || activeJobStatus === "running") && (
            <button
              type="button"
              onClick={() => onNavigate("research")}
              className="bm-glass-panel hidden cursor-pointer items-center gap-2 rounded-full border border-brand-soft-border px-3 py-1.5 font-mono text-[0.65rem] uppercase tracking-[0.1em] text-brand-ink shadow-lg sm:inline-flex"
            >
              <span className="bm-live-dot size-1.5 rounded-full bg-brand" aria-hidden="true" />
              Job {activeJobStatus}
            </button>
          )}

          <div className="bm-glass-panel flex items-center gap-1 rounded-full border border-line p-1 shadow-lg">
            <button
              type="button"
              onClick={onOpenPalette}
              title="Open command palette (Ctrl/Cmd + K)"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full px-2.5 py-1.5 font-mono text-[0.68rem] text-ink-secondary transition hover:bg-surface-muted hover:text-ink"
            >
              <svg className="size-3.5 text-brand" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <circle cx="11" cy="11" r="7" />
                <path strokeLinecap="round" d="m20 20-3.5-3.5" />
              </svg>
              <span className="hidden sm:inline">⌘K</span>
            </button>

            <ThemeToggle compact />

            {(profile || userEmail) && (
              <button
                type="button"
                onClick={() => {
                  setEditName(profile?.display_name ?? "");
                  setEditInst(profile?.institution ?? "");
                  setAccountOpen((v) => !v);
                  setEditingProfile(false);
                }}
                aria-expanded={accountOpen}
                aria-label="Account & settings menu"
                className="flex size-8 cursor-pointer items-center justify-center rounded-full bg-brand-soft font-mono text-[0.7rem] font-bold text-brand-ink ring-1 ring-brand-soft-border transition hover:ring-brand"
              >
                {initials || "BM"}
              </button>
            )}
          </div>

          {/* Floating Account Popover */}
          {accountOpen && (
            <div className="bm-card-glow bm-animate-in absolute right-0 top-12 w-72 overflow-hidden rounded-2xl">
              <div className="bm-accent-rule w-full" aria-hidden="true" />
              <div className="p-4">
                <div className="border-b border-line-subtle pb-3">
                  <div className="truncate text-sm font-semibold text-ink">
                    {profile?.display_name || userEmail}
                  </div>
                  <div className="truncate font-mono text-[0.7rem] text-ink-muted">
                    {userEmail}
                  </div>
                  {profile?.institution && (
                    <div className="mt-1 text-xs text-bio-ink">{profile.institution}</div>
                  )}
                </div>

                {editingProfile ? (
                  <form onSubmit={handleSave} className="mt-3 space-y-2.5">
                    <div>
                      <label htmlFor="pop-name" className="block text-[0.7rem] font-medium text-ink-secondary">
                        Display name
                      </label>
                      <input
                        id="pop-name"
                        value={editName}
                        onChange={(e) => setEditName(e.target.value)}
                        className="bm-input mt-1 py-1.5 text-xs"
                      />
                    </div>
                    <div>
                      <label htmlFor="pop-inst" className="block text-[0.7rem] font-medium text-ink-secondary">
                        Lab / Institution
                      </label>
                      <input
                        id="pop-inst"
                        value={editInst}
                        onChange={(e) => setEditInst(e.target.value)}
                        className="bm-input mt-1 py-1.5 text-xs"
                      />
                    </div>
                    <div className="flex gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => setEditingProfile(false)}
                        className="bm-btn-secondary flex-1 cursor-pointer rounded-lg py-1.5 text-xs font-medium"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={saving}
                        className="bm-btn-primary flex-1 cursor-pointer rounded-lg py-1.5 text-xs font-semibold"
                      >
                        {saving ? "Saving…" : "Save"}
                      </button>
                    </div>
                  </form>
                ) : (
                  <div className="mt-2 space-y-1 text-xs">
                    <button
                      type="button"
                      onClick={() => setEditingProfile(true)}
                      className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-ink-secondary transition hover:bg-surface-muted hover:text-ink"
                    >
                      <span>Edit profile</span>
                      <span aria-hidden="true">→</span>
                    </button>
                    <button
                      type="button"
                      onClick={toggleAmbientDna}
                      className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-ink-secondary transition hover:bg-surface-muted hover:text-ink"
                    >
                      <span>Ambient 3D DNA</span>
                      <span
                        className={`rounded px-1.5 py-0.5 font-mono text-[0.62rem] font-semibold uppercase ${
                          ambientDna
                            ? "bg-bio-soft text-bio-ink"
                            : "bg-surface-muted text-ink-muted"
                        }`}
                      >
                        {ambientDna ? "On" : "Off"}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setAccountOpen(false);
                        onReplayIntro();
                      }}
                      className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-ink-secondary transition hover:bg-surface-muted hover:text-ink"
                    >
                      <span>Replay 3D DNA intro</span>
                      <span className="font-mono text-[0.65rem] text-brand-ink">1BNA</span>
                    </button>
                    <button
                      type="button"
                      onClick={onSignOut}
                      className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-danger transition hover:bg-danger-soft"
                    >
                      <span>Sign out</span>
                      <span aria-hidden="true">↗</span>
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Full-bleed spacious workspace canvas */}
      <main className="mx-auto w-full max-w-6xl px-4 pb-32 pt-20 sm:px-6 lg:px-8 lg:pt-22">
        {children}

        <footer className="no-print mt-12 text-center font-mono text-[0.65rem] uppercase tracking-[0.1em] text-ink-muted">
          BioMind is a research-support platform · Not a clinical diagnostic tool · Press{" "}
          <kbd className="rounded border border-line bg-surface-muted px-1 py-0.5 text-ink-secondary">⌘K</kbd>{" "}
          to jump anywhere
        </footer>
      </main>

      {/* Floating Spatial Instrument Dock (Bottom Center) */}
      <nav
        aria-label="Primary workspace dock"
        className="no-print pointer-events-none fixed inset-x-0 bottom-4 z-30 flex justify-center px-3"
      >
        <div
          className="bm-glass-panel pointer-events-auto flex max-w-full items-center gap-1 overflow-x-auto rounded-full border border-line p-1.5"
          style={{ boxShadow: "var(--bm-shadow-elevated)" }}
        >
          {DOCK_ITEMS.map((item) => {
            const active = page === item.id || (page === "report" && reportReturnPage === item.id);
            const badge = badgeFor(item.id);
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                aria-current={active ? "page" : undefined}
                className={`relative flex shrink-0 cursor-pointer items-center gap-2 rounded-full px-3.5 py-2 text-xs font-medium transition ${
                  active
                    ? "bg-brand text-brand-ink-on shadow-sm"
                    : "text-ink-secondary hover:bg-surface-muted hover:text-ink"
                }`}
              >
                {item.icon(`size-4 ${active ? "text-brand-ink-on" : "text-ink-muted"}`)}
                <span className={active ? "inline" : "hidden sm:inline"}>{item.label}</span>
                {badge !== null && !active && (
                  <span className="bm-tabular hidden rounded-full bg-surface-muted px-1.5 py-0.5 font-mono text-[0.62rem] text-ink-muted md:inline">
                    {badge}
                  </span>
                )}
              </button>
            );
          })}

          {hasActiveReport && (
            <button
              type="button"
              onClick={() => onNavigate("report")}
              aria-current={page === "report" ? "page" : undefined}
              className={`flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full border px-3 py-2 text-xs font-medium transition ${
                page === "report"
                  ? "border-bio bg-bio-soft text-bio-ink"
                  : "border-bio-border bg-bio-soft/50 text-bio-ink hover:bg-bio-soft"
              }`}
            >
              <span className="size-1.5 rounded-full bg-bio" aria-hidden="true" />
              <span className="hidden sm:inline">Report</span>
            </button>
          )}
        </div>
      </nav>
    </div>
  );
}
