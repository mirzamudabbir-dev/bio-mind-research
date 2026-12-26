import { useState } from "react";
import type { NavPage } from "../types";
import type { UserProfile } from "../api";
import { BrandMark } from "./BrandMark";
import { ThemeToggle } from "./ThemeToggle";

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
  hasActiveReport: boolean;
  children: React.ReactNode;
}

const NAV_ITEMS: Array<{
  id: Exclude<NavPage, "report">;
  label: string;
  shortDesc: string;
  icon: (className: string) => React.ReactNode;
}> = [
  {
    id: "overview",
    label: "Overview",
    shortDesc: "Command center",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <rect x="3" y="3" width="7" height="7" rx="1.5" />
        <rect x="14" y="3" width="7" height="7" rx="1.5" />
        <rect x="3" y="14" width="7" height="7" rx="1.5" />
        <rect x="14" y="14" width="7" height="7" rx="1.5" />
      </svg>
    ),
  },
  {
    id: "research",
    label: "Analysis Workbench",
    shortDesc: "Run sequences & variants",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <path strokeLinecap="round" d="M6 3c0 5 12 5 12 10s-12 5-12 8M18 3c0 5-12 5-12 10s12 5 12 8" />
        <path strokeLinecap="round" d="M8 7h8M9.5 12h5M8 17h8" />
      </svg>
    ),
  },
  {
    id: "history",
    label: "Research Archive",
    shortDesc: "Saved runs & status",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4l2.5 2.5" />
        <path strokeLinecap="round" strokeLinejoin="round" d="M3.05 11a9 9 0 1 1 .5 4m-.5-4H7m-3.95 0V7" />
      </svg>
    ),
  },
  {
    id: "projects",
    label: "Team Projects",
    shortDesc: "Shared lab workspaces",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
        <circle cx="9" cy="7" r="4" />
        <path strokeLinecap="round" strokeLinejoin="round" d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
      </svg>
    ),
  },
  {
    id: "knowledge",
    label: "Knowledge Base",
    shortDesc: "Literature & RAG corpus",
    icon: (cls) => (
      <svg className={cls} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
        <path strokeLinecap="round" strokeLinejoin="round" d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z" />
      </svg>
    ),
  },
];

const PAGE_LABELS: Record<NavPage, string> = {
  overview: "Overview",
  research: "Analysis Workbench",
  history: "Research Archive",
  projects: "Team Projects",
  knowledge: "Knowledge Base",
  report: "Research Dossier",
};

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
  hasActiveReport,
  children,
}: AppShellProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [editName, setEditName] = useState(profile?.display_name ?? "");
  const [editInst, setEditInst] = useState(profile?.institution ?? "");
  const [savingProfile, setSavingProfile] = useState(false);

  const openProfile = () => {
    setEditName(profile?.display_name ?? "");
    setEditInst(profile?.institution ?? "");
    setProfileOpen((v) => !v);
  };

  const handleProfileSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      await onSaveProfile(editName.trim(), editInst.trim());
      setProfileOpen(false);
    } finally {
      setSavingProfile(false);
    }
  };

  const navigate = (next: NavPage) => {
    onNavigate(next);
    setDrawerOpen(false);
  };

  const badgeFor = (id: Exclude<NavPage, "report">) => {
    if (id === "history") return counts.history;
    if (id === "projects") return counts.projects;
    if (id === "knowledge") return counts.documents;
    return null;
  };

  const initials = (profile?.display_name || userEmail || "B")
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join("");

  const SidebarContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div className="space-y-6">
        {/* Brand */}
        <button
          type="button"
          onClick={() => navigate("overview")}
          className="flex w-full cursor-pointer items-center gap-3 rounded-xl px-2 py-1.5 text-left transition hover:bg-surface-muted/60"
        >
          <BrandMark className="size-9" />
          <div className="min-w-0">
            <div className="bm-display text-base font-bold leading-none tracking-tight text-ink">
              Bio<span className="text-brand">Mind</span>
            </div>
            <div className="mt-1 font-mono text-[0.62rem] uppercase tracking-[0.14em] text-ink-muted">
              Genomics Lab
            </div>
          </div>
        </button>

        {/* Quick CTA */}
        <button
          type="button"
          onClick={() => navigate("research")}
          className="bm-btn-primary flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl px-3.5 py-2.5 text-sm font-semibold"
        >
          <svg className="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
            <path strokeLinecap="round" d="M12 5v14M5 12h14" />
          </svg>
          <span>New Analysis</span>
        </button>

        {/* Navigation links */}
        <nav aria-label="Primary workspace navigation" className="space-y-1">
          <p className="px-3 pb-1.5 font-mono text-[0.62rem] font-semibold uppercase tracking-[0.14em] text-ink-muted">
            Modules
          </p>
          {NAV_ITEMS.map((item) => {
            const active = page === item.id || (page === "report" && reportReturnPage === item.id);
            const badge = badgeFor(item.id);
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => navigate(item.id)}
                aria-current={active ? "page" : undefined}
                className={`group relative flex w-full cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition ${
                  active
                    ? "bg-brand-soft text-brand-ink ring-1 ring-brand-soft-border"
                    : "text-ink-secondary hover:bg-surface-muted/70 hover:text-ink"
                }`}
              >
                {active && (
                  <span
                    aria-hidden="true"
                    className="absolute inset-y-2 left-0 w-1 rounded-r-full bg-brand"
                  />
                )}
                {item.icon(`size-[1.125rem] shrink-0 ${active ? "text-brand" : "text-ink-muted group-hover:text-ink"}`)}
                <span className="min-w-0 flex-1 truncate">{item.label}</span>
                {badge !== null && (
                  <span
                    className={`bm-tabular rounded-md px-1.5 py-0.5 font-mono text-[0.68rem] ${
                      active
                        ? "bg-brand/15 text-brand-ink"
                        : "bg-surface-muted text-ink-muted"
                    }`}
                  >
                    {badge}
                  </span>
                )}
              </button>
            );
          })}

          {hasActiveReport && (
            <button
              type="button"
              onClick={() => navigate("report")}
              aria-current={page === "report" ? "page" : undefined}
              className={`group relative mt-2 flex w-full cursor-pointer items-center gap-3 rounded-xl border border-dashed px-3 py-2 text-left text-xs font-medium transition ${
                page === "report"
                  ? "border-bio-border bg-bio-soft text-bio-ink"
                  : "border-line text-ink-muted hover:border-bio-border hover:text-ink"
              }`}
            >
              <span className="size-2 rounded-full bg-bio" aria-hidden="true" />
              <span className="flex-1 truncate">Active Report</span>
            </button>
          )}
        </nav>
      </div>

      {/* Bottom utility & profile */}
      <div className="space-y-3 border-t border-line-subtle pt-4">
        {(activeJobStatus === "queued" || activeJobStatus === "running") && (
          <div className="flex items-center gap-2 rounded-xl border border-brand-soft-border bg-brand-soft px-3 py-2 text-xs text-brand-ink">
            <span className="bm-live-dot size-2 rounded-full bg-brand" aria-hidden="true" />
            <span className="font-mono text-[0.7rem] uppercase tracking-[0.08em]">
              Job {activeJobStatus}
            </span>
          </div>
        )}

        <div className="flex items-center justify-between gap-2 px-1">
          <button
            type="button"
            onClick={onReplayIntro}
            className="cursor-pointer rounded-lg px-2 py-1 font-mono text-[0.65rem] uppercase tracking-[0.1em] text-ink-muted transition hover:bg-surface-muted hover:text-ink"
            title="Replay the 3D DNA intro animation"
          >
            ↻ Helix Intro
          </button>
          <ThemeToggle compact />
        </div>

        {(profile || userEmail) && (
          <div className="rounded-xl border border-line bg-surface-subtle p-2.5">
            <button
              type="button"
              onClick={openProfile}
              className="flex w-full cursor-pointer items-center gap-2.5 text-left"
            >
              <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-brand-soft font-mono text-xs font-semibold text-brand-ink ring-1 ring-brand-soft-border">
                {initials || "BM"}
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs font-semibold text-ink">
                  {profile?.display_name || userEmail}
                </div>
                <div className="truncate text-[0.68rem] text-ink-muted">
                  {profile?.institution || "Research profile"}
                </div>
              </div>
            </button>
            <button
              type="button"
              onClick={onSignOut}
              className="mt-2 w-full cursor-pointer rounded-lg border border-line py-1.5 text-xs font-medium text-ink-secondary transition hover:border-danger-border hover:bg-danger-soft hover:text-danger"
            >
              Sign out
            </button>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex min-h-dvh">
      {/* Desktop persistent sidebar */}
      <aside
        data-shell-sidebar
        className="bm-glass-panel sticky top-0 hidden h-dvh w-64 shrink-0 border-r border-line lg:block"
      >
        {SidebarContent}
      </aside>

      {/* Mobile slide-over sidebar */}
      {drawerOpen && (
        <div className="no-print fixed inset-0 z-40 flex lg:hidden">
          <button
            type="button"
            aria-label="Close navigation menu"
            onClick={() => setDrawerOpen(false)}
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
          />
          <aside className="relative z-10 h-full w-72 max-w-[85vw] border-r border-line bg-surface shadow-2xl">
            {SidebarContent}
          </aside>
        </div>
      )}

      {/* Main content area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="bm-glass-panel sticky top-0 z-20 border-b border-line">
          <div className="bm-accent-rule w-full" aria-hidden="true" />
          <div className="flex items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-8">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                aria-label="Open navigation menu"
                className="bm-btn-secondary inline-flex cursor-pointer rounded-lg p-2 lg:hidden"
              >
                <svg className="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                  <path strokeLinecap="round" d="M4 6h16M4 12h16M4 18h16" />
                </svg>
              </button>
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-[0.68rem] font-mono uppercase tracking-[0.12em] text-ink-muted">
                  <span className="hidden sm:inline">BioMind</span>
                  <span className="hidden sm:inline" aria-hidden="true">/</span>
                  <span className="text-brand-ink">{PAGE_LABELS[page]}</span>
                </div>
                <h1 className="bm-display truncate text-lg font-bold tracking-tight text-ink">
                  {PAGE_LABELS[page]}
                </h1>
              </div>
            </div>

            <div className="flex items-center gap-2.5">
              <span className="hidden items-center gap-1.5 rounded-full border border-bio-border bg-bio-soft px-2.5 py-1 font-mono text-[0.64rem] font-semibold uppercase tracking-[0.08em] text-bio-ink md:inline-flex">
                <span className="size-1.5 rounded-full bg-bio" aria-hidden="true" />
                Research Use Only
              </span>
              <div className="hidden sm:block">
                <ThemeToggle />
              </div>
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 space-y-6 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          {profileOpen && profile && (
            <form
              onSubmit={handleProfileSubmit}
              className="no-print bm-card bm-animate-in flex flex-wrap items-end gap-3 rounded-2xl p-5"
            >
              <div className="min-w-48 flex-1 space-y-1">
                <label htmlFor="prof-name" className="block text-xs font-medium text-ink-secondary">
                  Display name
                </label>
                <input
                  id="prof-name"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className="bm-input"
                />
              </div>
              <div className="min-w-48 flex-1 space-y-1">
                <label htmlFor="prof-inst" className="block text-xs font-medium text-ink-secondary">
                  Lab / Institution (optional)
                </label>
                <input
                  id="prof-inst"
                  value={editInst}
                  onChange={(e) => setEditInst(e.target.value)}
                  className="bm-input"
                />
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setProfileOpen(false)}
                  className="bm-btn-secondary cursor-pointer rounded-xl px-4 py-2.5 text-sm font-medium"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={savingProfile}
                  className="bm-btn-primary cursor-pointer rounded-xl px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
                >
                  {savingProfile ? "Saving…" : "Save profile"}
                </button>
              </div>
            </form>
          )}

          {children}
        </main>

        <footer className="no-print border-t border-line-subtle px-4 py-4 text-center text-xs text-ink-muted sm:px-6 lg:px-8">
          BioMind is a research-support platform, not a clinical diagnostic tool. Always verify
          genomic annotations and citations against primary databases.
        </footer>
      </div>
    </div>
  );
}
