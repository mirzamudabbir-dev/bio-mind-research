import { lazy, Suspense } from "react";
import type { InputMode, KnowledgeDoc, ProjectSummary, SavedSessionItem } from "../api";
import type { NavPage } from "../types";

const RealDna3D = lazy(() =>
  import("./RealDna3D").then((m) => ({ default: m.RealDna3D })),
);

interface OverviewDashboardProps {
  displayName: string;
  history: SavedSessionItem[];
  projects: ProjectSummary[];
  documents: KnowledgeDoc[];
  onStartMode: (mode: InputMode) => void;
  onNavigate: (page: NavPage) => void;
  onOpenReport: (researchId: string) => void;
  onReuseSession: (session: SavedSessionItem) => void;
}

const STATUS_STYLE: Record<string, string> = {
  completed: "border-verified-border bg-verified-soft text-verified",
  running: "border-brand-soft-border bg-brand-soft text-brand-ink",
  queued: "border-brand-soft-border bg-brand-soft text-brand-ink",
  failed: "border-danger-border bg-danger-soft text-danger",
  cancelled: "border-line bg-surface-muted text-ink-muted",
};

export function OverviewDashboard({
  displayName,
  history,
  projects,
  documents,
  onStartMode,
  onNavigate,
  onOpenReport,
  onReuseSession,
}: OverviewDashboardProps) {
  const completedCount = history.filter((h) => h.status === "completed").length;
  const activeCount = history.filter((h) => h.status === "running" || h.status === "queued").length;
  const totalChunks = documents.reduce((acc, d) => acc + (d.chunk_count || 0), 0);
  const recent = history.slice(0, 5);

  return (
    <div className="bm-animate-in space-y-6">
      {/* Hero Banner with live mini 3D helix */}
      <section className="bm-card-glow overflow-hidden rounded-3xl">
        <div className="bm-accent-rule w-full" aria-hidden="true" />
        <div className="relative grid items-center gap-6 p-6 sm:p-8 lg:grid-cols-12">
          <div className="relative z-10 space-y-4 lg:col-span-8">
            <div className="inline-flex items-center gap-2 rounded-full border border-brand-soft-border bg-brand-soft px-3 py-1 font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-brand-ink">
              <span className="bm-live-dot size-1.5 rounded-full bg-bio" aria-hidden="true" />
              BioMind Genomic Workspace
            </div>
            <h2 className="bm-display text-3xl font-bold leading-tight tracking-[-0.03em] text-ink sm:text-4xl">
              Welcome back, {displayName}.
            </h2>
            <p className="max-w-[60ch] text-sm leading-relaxed text-ink-secondary sm:text-base">
              Launch an evidence-backed DNA sequence, variant, or combined investigation—grounded
              in assembly-checked annotations and your indexed literature corpus.
            </p>
            <div className="flex flex-wrap gap-3 pt-1">
              <button
                type="button"
                onClick={() => onStartMode("sequence")}
                className="bm-btn-primary cursor-pointer rounded-xl px-5 py-2.5 text-sm font-semibold"
              >
                Analyze DNA Sequence
              </button>
              <button
                type="button"
                onClick={() => onStartMode("variant")}
                className="bm-btn-secondary cursor-pointer rounded-xl px-4 py-2.5 text-sm font-medium"
              >
                Inspect Genetic Variant
              </button>
              <button
                type="button"
                onClick={() => onNavigate("knowledge")}
                className="bm-btn-secondary cursor-pointer rounded-xl px-4 py-2.5 text-sm font-medium"
              >
                Upload Papers
              </button>
            </div>
          </div>

          <div className="relative hidden h-60 overflow-hidden rounded-2xl border border-line bg-[#080B10] lg:col-span-4 lg:block">
            <img
              src="/dna-studio.jpg"
              alt=""
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-55"
            />
            <div className="absolute inset-0">
              <Suspense fallback={null}>
                <RealDna3D mode="hero" interactive tiltZ={-0.38} distance={48} speed={0.75} particles={false} />
              </Suspense>
            </div>
            <span className="pointer-events-none absolute bottom-2.5 right-3 rounded-full border border-white/15 bg-black/60 px-2 py-0.5 font-mono text-[0.58rem] uppercase tracking-[0.12em] text-[#FBBF24] backdrop-blur-md">
              PDB: 1BNA · CPK 3D
            </span>
          </div>
        </div>
      </section>

      {/* KPI Metrics Row */}
      <section aria-label="Workspace metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          {
            label: "Total Runs",
            value: history.length,
            sub: activeCount > 0 ? `${activeCount} active now` : "All jobs settled",
            accent: "bg-brand",
          },
          {
            label: "Completed Reports",
            value: completedCount,
            sub: history.length > 0 ? `${Math.round((completedCount / history.length) * 100)}% completion rate` : "Ready for first run",
            accent: "bg-bio",
          },
          {
            label: "Team Projects",
            value: projects.length,
            sub: "Shared lab workspaces",
            accent: "bg-neural",
          },
          {
            label: "Indexed Papers",
            value: documents.length,
            sub: `${totalChunks.toLocaleString()} searchable chunks`,
            accent: "bg-warning",
          },
        ].map((kpi) => (
          <div key={kpi.label} className="bm-card rounded-2xl p-5 transition hover:border-line-input">
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                {kpi.label}
              </span>
              <span className={`size-2 rounded-full ${kpi.accent}`} aria-hidden="true" />
            </div>
            <div className="bm-display bm-tabular mt-2 text-3xl font-bold tracking-tight text-ink">
              {kpi.value}
            </div>
            <p className="mt-1 text-xs text-ink-muted">{kpi.sub}</p>
          </div>
        ))}
      </section>

      {/* Quick-Launch Modes */}
      <section className="space-y-3">
        <div className="flex items-baseline justify-between gap-2">
          <h3 className="bm-display text-base font-semibold tracking-tight text-ink">
            Start a Research Mode
          </h3>
          <span className="font-mono text-[0.65rem] uppercase tracking-[0.12em] text-ink-muted">
            Select Input Contract
          </span>
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          {(
            [
              {
                id: "sequence" as InputMode,
                tag: "Mode 01",
                title: "DNA Sequence",
                desc: "Paste raw nucleotide letters or upload a FASTA file for DNABERT-2 analysis and literature grounding.",
                badgeClass: "border-bio-border bg-bio-soft text-bio-ink",
              },
              {
                id: "variant" as InputMode,
                tag: "Mode 02",
                title: "Genetic Variant",
                desc: "Inspect rsID, HGVS notation, or genomic coordinates with explicit GRCh37 / GRCh38 validation.",
                badgeClass: "border-brand-soft-border bg-brand-soft text-brand-ink",
              },
              {
                id: "combined" as InputMode,
                tag: "Mode 03",
                title: "Combined Analysis",
                desc: "Evaluate a DNA snippet alongside a specific genetic change in a single unified dossier.",
                badgeClass: "border-neural-border bg-neural-soft text-neural",
              },
            ]
          ).map((card) => (
            <button
              key={card.id}
              type="button"
              onClick={() => onStartMode(card.id)}
              className="bm-card group flex cursor-pointer flex-col items-start rounded-2xl p-5 text-left transition hover:-translate-y-0.5 hover:border-brand-soft-border"
            >
              <span
                className={`rounded-md border px-2 py-0.5 font-mono text-[0.64rem] font-semibold uppercase tracking-[0.1em] ${card.badgeClass}`}
              >
                {card.tag}
              </span>
              <h4 className="bm-display mt-3 text-lg font-semibold text-ink group-hover:text-brand-ink">
                {card.title}
              </h4>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-secondary">{card.desc}</p>
              <span className="mt-4 inline-flex items-center gap-1.5 font-mono text-xs font-medium text-brand-ink">
                Launch <span aria-hidden="true" className="transition group-hover:translate-x-1">→</span>
              </span>
            </button>
          ))}
        </div>
      </section>

      {/* Recent Activity + Architecture Strip */}
      <div className="grid gap-6 xl:grid-cols-12">
        <section className="bm-card rounded-2xl p-6 xl:col-span-8">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="bm-display text-base font-semibold tracking-tight text-ink">
                Recent Research Runs
              </h3>
              <p className="text-xs text-ink-muted">Latest activity across personal and project scopes</p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("history")}
              className="bm-btn-secondary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-medium"
            >
              View archive
            </button>
          </div>

          {recent.length === 0 ? (
            <div className="mt-4 rounded-xl border border-dashed border-line bg-surface-subtle/50 p-6 text-center">
              <p className="text-sm font-medium text-ink">No research runs yet</p>
              <p className="mt-1 text-xs text-ink-muted">
                Start your first DNA sequence or variant analysis to build your archive.
              </p>
            </div>
          ) : (
            <ul className="mt-4 divide-y divide-line-subtle">
              {recent.map((item) => (
                <li key={item.research_id} className="flex flex-wrap items-center justify-between gap-3 py-3.5">
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-semibold text-ink">
                      {item.research_question}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                      <span className="bm-tabular rounded bg-surface-muted px-1.5 py-0.5 font-mono text-[0.7rem] text-ink-secondary">
                        {item.research_id}
                      </span>
                      <span className="capitalize">{item.input_type}</span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[0.65rem] font-semibold uppercase ${
                          STATUS_STYLE[item.status] ?? STATUS_STYLE.cancelled
                        }`}
                      >
                        {item.status}
                      </span>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => onReuseSession(item)}
                      className="bm-btn-secondary cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium"
                    >
                      Reuse
                    </button>
                    <button
                      type="button"
                      onClick={() => onOpenReport(item.research_id)}
                      className="bm-btn-primary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold"
                    >
                      Open
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="bm-card rounded-2xl p-6 xl:col-span-4">
          <p className="font-mono text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
            Active Stack
          </p>
          <h3 className="bm-display mt-1 text-base font-semibold tracking-tight text-ink">
            Verified Pipeline
          </h3>
          <ul className="mt-4 space-y-2.5 text-xs">
            {[
              { name: "DNABERT-2 117M", role: "Sequence representation", dot: "bg-bio" },
              { name: "BGE-small-en-v1.5", role: "Dense embeddings", dot: "bg-brand" },
              { name: "PostgreSQL + pgvector", role: "FTS + vector hybrid store", dot: "bg-brand" },
              { name: "RRF + BGE-reranker", role: "Fusion & cross-encoding", dot: "bg-neural" },
              { name: "Qwen3-0.6B", role: "Report synthesis baseline", dot: "bg-warning" },
            ].map((mod) => (
              <li
                key={mod.name}
                className="flex items-center justify-between gap-2 rounded-xl border border-line-subtle bg-surface-subtle/60 px-3.5 py-2.5"
              >
                <div className="flex items-center gap-2.5">
                  <span className={`size-2 rounded-full ${mod.dot}`} aria-hidden="true" />
                  <div>
                    <div className="font-mono text-[0.75rem] font-semibold text-ink">{mod.name}</div>
                    <div className="text-[0.68rem] text-ink-muted">{mod.role}</div>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
