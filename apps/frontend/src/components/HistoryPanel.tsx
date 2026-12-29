import { useMemo, useState } from "react";
import type { InputMode, SavedSessionItem } from "../api";
import { DnaCardLoader } from "./DnaCardLoader";
import { ThemeSelect } from "./ThemeSelect";

interface HistoryPanelProps {
  history: SavedSessionItem[];
  onRefresh: () => Promise<void>;
  onOpenReport: (researchId: string) => void;
  onReuseInputs: (item: SavedSessionItem) => void;
  onCancelJob?: (researchId: string) => Promise<void>;
}

const STATUS_BADGE: Record<string, { label: string; glyph: string; cls: string }> = {
  completed: {
    label: "Completed",
    glyph: "✓",
    cls: "border-verified-border bg-verified-soft text-verified",
  },
  running: {
    label: "Running",
    glyph: "●",
    cls: "border-brand-soft-border bg-brand-soft text-brand-ink",
  },
  queued: {
    label: "Queued",
    glyph: "◌",
    cls: "border-brand-soft-border bg-brand-soft text-brand-ink",
  },
  failed: {
    label: "Failed",
    glyph: "!",
    cls: "border-danger-border bg-danger-soft text-danger",
  },
  cancelled: {
    label: "Cancelled",
    glyph: "×",
    cls: "border-line bg-surface-muted text-ink-muted",
  },
};

function formatDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function HistoryPanel({
  history,
  onRefresh,
  onOpenReport,
  onReuseInputs,
  onCancelJob,
}: HistoryPanelProps) {
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [modeFilter, setModeFilter] = useState<"all" | InputMode>("all");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [cancellingId, setCancellingId] = useState<string | null>(null);

  const handleCancelRow = async (researchId: string) => {
    if (!onCancelJob) return;
    setCancellingId(researchId);
    try {
      await onCancelJob(researchId);
    } finally {
      setCancellingId(null);
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  };

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return history.filter((item) => {
      if (statusFilter !== "all" && item.status !== statusFilter) return false;
      if (modeFilter !== "all" && item.input_type !== modeFilter) return false;
      if (!q) return true;
      return (
        item.research_question.toLowerCase().includes(q) ||
        item.research_id.toLowerCase().includes(q) ||
        (item.project_name ?? "").toLowerCase().includes(q)
      );
    });
  }, [history, query, statusFilter, modeFilter]);

  const handleCopy = async (id: string) => {
    try {
      await navigator.clipboard.writeText(id);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 1500);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <div className="bm-animate-in space-y-5">
      <section className="bm-card rounded-2xl p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
              Session Ledger
            </p>
            <h2 className="bm-display mt-0.5 text-xl font-bold tracking-tight text-ink">
              Research Archive
            </h2>
          </div>
          <button
            type="button"
            disabled={refreshing}
            onClick={handleRefresh}
            className="bm-btn-secondary cursor-pointer rounded-xl px-3.5 py-2 text-xs font-medium disabled:opacity-60"
          >
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
        </div>

        {/* Search & Filter Toolbar */}
        <div className="mt-5 grid gap-3 md:grid-cols-12">
          <div className="md:col-span-6">
            <label htmlFor="archive-search" className="visually-hidden">
              Search research history
            </label>
            <input
              id="archive-search"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by question, research ID, or project…"
              className="bm-input"
            />
          </div>
          <div className="md:col-span-3">
            <label htmlFor="archive-status" className="visually-hidden">
              Filter by status
            </label>
            <ThemeSelect
              id="archive-status"
              value={statusFilter}
              onChange={setStatusFilter}
              options={[
                { value: "all", label: "All statuses" },
                { value: "completed", label: "Completed" },
                { value: "running", label: "Running" },
                { value: "queued", label: "Queued" },
                { value: "failed", label: "Failed" },
                { value: "cancelled", label: "Cancelled" },
              ]}
            />
          </div>
          <div className="md:col-span-3">
            <label htmlFor="archive-mode" className="visually-hidden">
              Filter by input type
            </label>
            <ThemeSelect
              id="archive-mode"
              value={modeFilter}
              onChange={(v) => setModeFilter(v as "all" | InputMode)}
              options={[
                { value: "all", label: "All modes" },
                { value: "sequence", label: "DNA Sequence" },
                { value: "variant", label: "Genetic Variant" },
                { value: "combined", label: "Combined" },
                { value: "compare", label: "Compare DNA" },
              ]}
            />
          </div>
        </div>

        <p className="bm-tabular mt-3 font-mono text-[0.7rem] text-ink-muted">
          Showing {filtered.length} of {history.length} saved run{history.length === 1 ? "" : "s"}
        </p>

        {refreshing ? (
          <DnaCardLoader
            label="Refreshing research archive…"
            sublabel="Fetching saved runs"
            className="mt-4"
          />
        ) : filtered.length === 0 ? (
          <div className="mt-4 rounded-xl border border-dashed border-line bg-surface-subtle/50 p-8 text-center">
            <p className="text-sm font-medium text-ink">
              {history.length === 0 ? "No saved research runs yet" : "No runs match your filters"}
            </p>
            <p className="mt-1 text-xs text-ink-muted">
              {history.length === 0
                ? "Launch a run from Analysis Workbench to populate your archive."
                : "Try clearing the search query or switching filters."}
            </p>
          </div>
        ) : (
          <ul className="mt-4 space-y-3">
            {filtered.map((item) => {
              const badge = STATUS_BADGE[item.status] ?? STATUS_BADGE.cancelled;
              return (
                <li
                  key={item.research_id}
                  className="rounded-xl border border-line bg-surface-subtle/40 p-4 transition hover:border-line-input-hover hover:bg-surface"
                >
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="min-w-0 flex-1 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase ${badge.cls}`}
                        >
                          <span aria-hidden="true">{badge.glyph}</span>
                          {badge.label}
                        </span>
                        <span className="rounded-md border border-line bg-surface px-2 py-0.5 font-mono text-[0.68rem] capitalize text-ink-secondary">
                          {item.input_type}
                        </span>
                        <span className="text-xs text-ink-muted">
                          {item.project_name ? `Project: ${item.project_name}` : "Personal"}
                        </span>
                      </div>
                      <h3 className="text-sm font-semibold leading-snug text-ink sm:text-[0.9375rem]">
                        {item.research_question}
                      </h3>
                      <div className="flex flex-wrap items-center gap-3 text-xs text-ink-muted">
                        <button
                          type="button"
                          onClick={() => handleCopy(item.research_id)}
                          className="bm-tabular inline-flex cursor-pointer items-center gap-1.5 rounded bg-surface-muted px-2 py-0.5 font-mono text-[0.7rem] text-ink-secondary transition hover:text-brand-ink"
                          title="Copy research ID"
                        >
                          <span>{item.research_id}</span>
                          <span className="text-[0.65rem]">
                            {copiedId === item.research_id ? "✓" : "⧉"}
                          </span>
                        </button>
                        <span className="bm-tabular font-mono text-[0.7rem]">
                          {formatDate(item.updated_at || item.created_at)}
                        </span>
                      </div>
                    </div>

                    <div className="flex shrink-0 gap-2">
                      {(item.status === "queued" || item.status === "running") && onCancelJob && (
                        <button
                          type="button"
                          disabled={cancellingId === item.research_id}
                          onClick={() => handleCancelRow(item.research_id)}
                          className="cursor-pointer rounded-lg border border-danger-border bg-danger-soft px-3 py-2 text-xs font-medium text-danger transition hover:opacity-90 disabled:opacity-50"
                        >
                          {cancellingId === item.research_id ? "Cancelling…" : "Cancel"}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => onReuseInputs(item)}
                        className="bm-btn-secondary cursor-pointer rounded-lg px-3 py-2 text-xs font-medium"
                      >
                        Reuse inputs
                      </button>
                      <button
                        type="button"
                        onClick={() => onOpenReport(item.research_id)}
                        className="bm-btn-primary cursor-pointer rounded-lg px-3.5 py-2 text-xs font-semibold"
                      >
                        Open report
                      </button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
