import { useEffect, useRef, useState } from "react";
import type { NavPage } from "../types";
import type { UserProfile } from "../api";
import { ThemeToggle } from "./ThemeToggle";

const AMBIENT_KEY = "biomind-ambient-dna";

function detectShortcutLabel(): string | null {
  if (typeof window === "undefined" || typeof navigator === "undefined") return null;
  const ua = navigator.userAgent || "";
  const isMobileUa = /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(ua);
  const isCoarsePointer = window.matchMedia("(pointer: coarse)").matches;
  if (isMobileUa || isCoarsePointer) return null;

  const navData = navigator as Navigator & { userAgentData?: { platform?: string } };
  const platform = (navData.userAgentData?.platform || navigator.platform || ua).toLowerCase();
  return platform.includes("mac") ? "⌘K" : "Ctrl+K";
}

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
 * - Frameless editorial BioMind lockup with the real colorless DNA image (no oval pill, no RUO in header)
 * - Discreet top-right controls (theme toggle tucked inside account menu)
 * - Wide full-bleed fluid canvas (max-w-[1480px])
 * - Clear Apple-style Liquid Glass floating bottom dock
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
  const [shortcutLabel, setShortcutLabel] = useState<string | null>(() => detectShortcutLabel());
  const [ambientDna, setAmbientDna] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(AMBIENT_KEY) !== "0";
    } catch {
      return true;
    }
  });
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const mq = window.matchMedia("(pointer: coarse)");
    const update = () => setShortcutLabel(detectShortcutLabel());
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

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
      {/* Full-screen Ambient Real Colorless DNA Stage */}
      <div
        aria-hidden="true"
        className="no-print pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-canvas"
      >
        <img
          src="/dna-studio.jpg"
          alt=""
          className={`h-full w-full object-cover ${ambientDna ? "bm-ambient-drift" : ""}`}
          style={{ opacity: "var(--bm-ambient-img-opacity)" }}
        />

        {ambientDna && (
          <div className="absolute inset-0 overflow-hidden opacity-[0.14]">
            <div
              className="bm-caustic-sweep h-full w-1/3"
              style={{
                background:
                  "linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.22) 50%, transparent 100%)",
              }}
            />
          </div>
        )}

        <div
          className="absolute inset-0"
          style={{ background: "var(--bm-ambient-scrim)" }}
        />
      </div>

      {/* Hairline optical silver rule at viewport crown */}
      <div className="bm-accent-rule no-print fixed inset-x-0 top-0 z-30" aria-hidden="true" />

      {/* Frameless Top Edge — safe-area aware for iPhone notch / Dynamic Island */}
      <header className="no-print relative z-30 mx-auto flex w-full max-w-[1480px] items-center justify-between gap-3 px-4 pt-[max(1.25rem,env(safe-area-inset-top))] sm:px-8 sm:pt-6 lg:px-10">
        {/* Frameless BioMind brand mark using the REAL colorless DNA image (no oval pill, no RUO) */}
        <button
          type="button"
          onClick={() => onNavigate("overview")}
          className="group flex cursor-pointer items-center gap-3 text-left transition focus-visible:outline-offset-4"
        >
          <span className="relative block h-8 w-12 overflow-hidden rounded-[7px] border border-line bg-[#07080B] shadow-md transition group-hover:border-line-input-hover">
            <img
              src="/dna-studio.jpg"
              alt=""
              aria-hidden="true"
              className="h-full w-full object-cover transition duration-500 group-hover:scale-110"
            />
          </span>
          <span className="bm-display text-xl font-bold tracking-[-0.03em] text-ink">
            Bio<span className="font-light text-ink-muted">Mind</span>
          </span>
        </button>

        {/* Right utility controls — Search trigger + Avatar popover (Theme toggle lives deeper inside!) */}
        <div ref={menuRef} className="relative flex items-center gap-2.5">
          {(activeJobStatus === "queued" || activeJobStatus === "running") && (
            <button
              type="button"
              onClick={() => onNavigate("research")}
              className="bm-liquid-glass hidden cursor-pointer items-center gap-2 rounded-full px-3.5 py-1.5 font-mono text-[0.65rem] uppercase tracking-[0.1em] text-ink sm:inline-flex"
            >
              <span className="bm-live-dot size-1.5 rounded-full bg-brand" aria-hidden="true" />
              Job {activeJobStatus}
            </button>
          )}

          <button
            type="button"
            onClick={onOpenPalette}
            title={shortcutLabel ? `Search & jump (${shortcutLabel})` : "Search & jump"}
            className="bm-liquid-glass inline-flex h-9 cursor-pointer items-center gap-2.5 rounded-full px-3.5 text-[0.8125rem] font-medium text-ink/90 transition hover:text-ink"
          >
            <svg className="relative z-10 size-3.5 opacity-75" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              <circle cx="11" cy="11" r="7" />
              <path strokeLinecap="round" d="m20 20-3.5-3.5" />
            </svg>
            <span className="relative z-10 hidden sm:inline">Search</span>
            {shortcutLabel && (
              <kbd className="relative z-10 hidden rounded-md border border-line bg-surface-muted/60 px-1.5 py-0.5 font-mono text-[0.62rem] font-normal leading-none text-ink-muted sm:inline">
                {shortcutLabel}
              </kbd>
            )}
          </button>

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
              aria-label="Account and settings menu"
              className="bm-liquid-glass flex size-9 cursor-pointer items-center justify-center rounded-full text-xs font-semibold tracking-wide text-ink transition hover:brightness-110"
            >
              <span className="relative z-10">{initials || "BM"}</span>
            </button>
          )}

          {/* Floating Liquid Glass Account & Preferences Popover (never pushes top bar down!) */}
          {accountOpen && (
            <div
              role="menu"
              aria-label="Account and preferences"
              className="bm-liquid-popover bm-animate-in absolute right-0 top-12 z-50 w-[min(19rem,calc(100vw-2rem))] overflow-hidden rounded-3xl"
            >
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
                  <div className="mt-2.5 space-y-1 text-xs">
                    <div className="flex items-center justify-between rounded-lg px-2.5 py-2 text-ink-secondary">
                      <span>Appearance</span>
                      <ThemeToggle />
                    </div>
                    <button
                      type="button"
                      onClick={toggleAmbientDna}
                      className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-ink-secondary transition hover:bg-surface-muted hover:text-ink"
                    >
                      <span>Ambient DNA motion</span>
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
                      onClick={() => setEditingProfile(true)}
                      className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-ink-secondary transition hover:bg-surface-muted hover:text-ink"
                    >
                      <span>Edit profile</span>
                      <span aria-hidden="true">→</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setAccountOpen(false);
                        onReplayIntro();
                      }}
                      className="flex w-full cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-ink-secondary transition hover:bg-surface-muted hover:text-ink"
                    >
                      <span>Replay DNA intro</span>
                      <span aria-hidden="true">↻</span>
                    </button>
                    <div className="my-1 border-t border-line-subtle" />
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
      </header>

      {/* Wide full-bleed fluid workspace canvas — safe-area bottom clearance for dock */}
      <main className="mx-auto w-full max-w-[1480px] px-4 pb-[calc(6.75rem+env(safe-area-inset-bottom))] pt-6 sm:px-8 sm:pt-8 lg:px-10">
        {children}

        <footer className="no-print mt-12 flex flex-wrap items-center justify-between gap-3 border-t border-line-subtle pt-5 text-xs text-ink-muted">
          <span>Research Use Only — not a clinical diagnostic tool.</span>
          <button
            type="button"
            onClick={onOpenPalette}
            className="inline-flex cursor-pointer items-center gap-1.5 text-ink-muted transition hover:text-ink"
          >
            <span>Quick jump</span>
            {shortcutLabel && (
              <kbd className="rounded border border-line bg-surface-subtle px-1.5 py-0.5 font-mono text-[0.65rem] text-ink-secondary">
                {shortcutLabel}
              </kbd>
            )}
          </button>
        </footer>
      </main>

      {/* Modern Minimal Liquid Glass Floating Bottom Dock — safe-area aware */}
      <nav
        aria-label="Primary workspace dock"
        className="no-print pointer-events-none fixed inset-x-0 bottom-[max(1rem,env(safe-area-inset-bottom))] z-30 flex justify-center px-2.5 sm:px-4"
      >
        <div className="bm-liquid-glass pointer-events-auto flex max-w-[calc(100vw-1.25rem)] items-center gap-0.5 overflow-x-auto rounded-full p-1 [scrollbar-width:none] sm:p-1.5 [&::-webkit-scrollbar]:hidden">
          {DOCK_ITEMS.map((item) => {
            const active = page === item.id || (page === "report" && reportReturnPage === item.id);
            const badge = badgeFor(item.id);
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                aria-current={active ? "page" : undefined}
                aria-label={item.label}
                className={`relative z-10 flex min-h-10 shrink-0 cursor-pointer items-center gap-1.5 rounded-full px-3 py-2 text-[0.8125rem] font-medium tracking-[-0.01em] transition duration-150 sm:gap-2 sm:px-3.5 ${
                  active
                    ? "bm-liquid-pill-active"
                    : "text-ink-secondary hover:bg-white/[0.06] hover:text-ink"
                }`}
              >
                {item.icon(`size-[1.05rem] ${active ? "opacity-100" : "opacity-70"}`)}
                <span className={active ? "inline" : "hidden sm:inline"}>{item.label}</span>
                {badge !== null && !active && (
                  <span className="bm-tabular hidden font-mono text-[0.65rem] opacity-50 md:inline">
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
              className={`relative z-10 flex shrink-0 cursor-pointer items-center gap-1.5 rounded-xl px-3.5 py-2 text-[0.8125rem] font-medium transition duration-150 sm:rounded-full ${
                page === "report"
                  ? "bm-liquid-pill-active"
                  : "text-ink-secondary hover:bg-white/[0.06] hover:text-ink"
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
