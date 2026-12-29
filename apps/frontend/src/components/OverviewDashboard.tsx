import type { InputMode, KnowledgeDoc, ProjectSummary, SavedSessionItem } from "../api";
import type { NavPage } from "../types";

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

/**
 * Ensures honorific titles like "Dr." or "Prof." stay glued to the name
 * on the same line no matter the length of the name.
 */
function formatGreetingName(raw: string): string {
  return raw
    .trim()
    .replace(/\b(Dr|Prof|Mr|Ms|Mrs)\.\s+/gi, "$1.\u00A0");
}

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
  const recent = history.slice(0, 6);
  const gluedName = formatGreetingName(displayName);

  return (
    <div className="bm-animate-in space-y-6">
      {/* Wide Editorial Hero — single primary CTA, full 4-sided prism rim, honorific glued to name */}
      <section className="bm-card-glow overflow-hidden rounded-3xl">
        <div className="relative grid items-center gap-6 p-6 sm:p-9 lg:grid-cols-12">
          <div className="relative z-10 space-y-4 lg:col-span-7">
            <h1
              className="bm-display font-bold leading-[1.12] tracking-[-0.03em] text-ink"
              style={{ fontSize: "clamp(1.65rem, 3.6vw, 2.75rem)" }}
            >
              Welcome back,{" "}
              <span className="whitespace-nowrap">{gluedName}.</span>
            </h1>
            <p className="max-w-[62ch] text-sm leading-relaxed text-ink-secondary sm:text-base">
              Run evidence-backed DNA sequence, variant, or combined investigations grounded in
              assembly-checked annotations and your literature corpus.
            </p>
            <div className="pt-1">
              <button
                type="button"
                onClick={() => onStartMode("sequence")}
                className="bm-btn-primary inline-flex cursor-pointer items-center gap-2 rounded-xl px-6 py-3 text-sm font-semibold"
              >
                <span>Start Analysis</span>
                <span aria-hidden="true">→</span>
              </button>
            </div>
          </div>

          <div className="relative hidden h-56 overflow-hidden rounded-2xl border border-line bg-[#07080B] lg:col-span-5 lg:block">
            <img
              src="/dna-studio.jpg"
              alt=""
              aria-hidden="true"
              className="bm-ambient-drift pointer-events-none h-full w-full object-cover opacity-90"
            />
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0"
              style={{
                background:
                  "radial-gradient(ellipse 75% 75% at 50% 50%, transparent 25%, rgba(7,8,11,0.72) 100%)",
              }}
            />
          </div>
        </div>
      </section>

      {/* KPI Metrics Row — Upload Papers tucked calmly inside Indexed Papers */}
      <section aria-label="Workspace metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="bm-card rounded-2xl p-5 transition hover:border-line-input">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
              Total Runs
            </span>
            <span className="size-2 rounded-full bg-brand" aria-hidden="true" />
          </div>
          <div className="bm-display bm-tabular mt-2 text-3xl font-bold tracking-tight text-ink">
            {history.length}
          </div>
          <p className="mt-1 text-xs text-ink-muted">
            {activeCount > 0 ? `${activeCount} active now` : "All jobs settled"}
          </p>
        </div>

        <div className="bm-card rounded-2xl p-5 transition hover:border-line-input">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
              Completed Reports
            </span>
            <span className="size-2 rounded-full bg-bio" aria-hidden="true" />
          </div>
          <div className="bm-display bm-tabular mt-2 text-3xl font-bold tracking-tight text-ink">
            {completedCount}
          </div>
          <p className="mt-1 text-xs text-ink-muted">
            {history.length > 0
              ? `${Math.round((completedCount / history.length) * 100)}% completion rate`
              : "Ready for first run"}
          </p>
        </div>

        <button
          type="button"
          onClick={() => onNavigate("projects")}
          className="bm-card cursor-pointer rounded-2xl p-5 text-left transition hover:border-line-input"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
              Team Projects
            </span>
            <span className="size-2 rounded-full bg-neural" aria-hidden="true" />
          </div>
          <div className="bm-display bm-tabular mt-2 text-3xl font-bold tracking-tight text-ink">
            {projects.length}
          </div>
          <p className="mt-1 text-xs text-ink-muted">Shared lab workspaces</p>
        </button>

        {/* Upload Papers placed calmly inside Literature Corpus card */}
        <div className="bm-card flex flex-col justify-between rounded-2xl p-5 transition hover:border-line-input">
          <div>
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                Indexed Papers
              </span>
              <span className="size-2 rounded-full bg-warning" aria-hidden="true" />
            </div>
            <div className="bm-display bm-tabular mt-2 text-3xl font-bold tracking-tight text-ink">
              {documents.length}
            </div>
          </div>
          <div className="mt-2 flex items-center justify-between gap-2">
            <span className="text-xs text-ink-muted">{totalChunks.toLocaleString()} chunks</span>
            <button
              type="button"
              onClick={() => onNavigate("knowledge")}
              className="cursor-pointer rounded-lg border border-line bg-surface-subtle px-2.5 py-1 font-mono text-[0.66rem] font-medium text-ink transition hover:border-brand hover:text-brand-ink"
            >
              + Upload
            </button>
          </div>
        </div>
      </section>

      {/* Quick-Launch Mode Cards */}
      <section className="space-y-3">
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="bm-display text-base font-semibold tracking-tight text-ink">
            Input Modes
          </h2>
          <span className="font-mono text-[0.65rem] uppercase tracking-[0.12em] text-ink-muted">
            Select Input Contract
          </span>
        </div>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {(
            [
              {
                id: "sequence" as InputMode,
                tag: "Mode 01",
                title: "DNA Sequence",
                desc: "Paste raw nucleotide letters or upload a FASTA file for DNABERT-2 analysis and literature grounding.",
              },
              {
                id: "variant" as InputMode,
                tag: "Mode 02",
                title: "Genetic Variant",
                desc: "Inspect rsID, HGVS notation, or genomic coordinates with explicit GRCh37 / GRCh38 validation.",
              },
              {
                id: "combined" as InputMode,
                tag: "Mode 03",
                title: "Combined Analysis",
                desc: "Evaluate a DNA snippet alongside a specific genetic change in a single unified dossier.",
              },
              {
                id: "compare" as InputMode,
                tag: "Mode 04",
                title: "Compare DNA",
                desc: "Compare 2 or more DNA sequences to detect exact matches, align differences, and build a combined report.",
              },
            ]
          ).map((card) => (
            <button
              key={card.id}
              type="button"
              onClick={() => onStartMode(card.id)}
              className="bm-card group flex cursor-pointer flex-col items-start rounded-2xl p-5 text-left transition duration-200 hover:-translate-y-0.5 hover:border-bio-border"
            >
              <span className="rounded-md border border-line bg-surface-muted px-2 py-0.5 font-mono text-[0.64rem] font-semibold uppercase tracking-[0.1em] text-ink-secondary transition duration-200 group-hover:border-bio-border group-hover:bg-bio-soft group-hover:text-bio-ink">
                {card.tag}
              </span>
              <h3 className="bm-display mt-3 text-lg font-semibold text-ink transition duration-200 group-hover:text-bio-ink">
                {card.title}
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-secondary">{card.desc}</p>
              <span className="mt-4 inline-flex items-center gap-1.5 font-mono text-xs font-medium text-ink-muted transition duration-200 group-hover:text-bio-ink">
                Open mode <span aria-hidden="true" className="transition group-hover:translate-x-1">→</span>
              </span>
            </button>
          ))}
        </div>
      </section>

      {/* Recent Activity + Active Pipeline Stack */}
      <div className="grid gap-6 xl:grid-cols-12">
        <section className="bm-card rounded-2xl p-6 xl:col-span-8">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="bm-display text-base font-semibold tracking-tight text-ink">
                Recent Research Runs
              </h2>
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
                Click Start Analysis above to build your research archive.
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

        <section className="bm-card flex flex-col justify-between rounded-2xl p-6 xl:col-span-4">
          <div>
            <p className="font-mono text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
              Active Stack
            </p>
            <h2 className="bm-display mt-1 text-base font-semibold tracking-tight text-ink">
              Verified Pipeline
            </h2>
            <div className="mt-4 space-y-3.5 text-xs">
              {[
                {
                  group: "AI Models",
                  items: [
                    { name: "DNABERT-2 117M", role: "768-dim BPE sequence encoder", dot: "bg-bio" },
                    { name: "DNABERT-S 117M", role: "768-dim curated species panel", dot: "bg-bio" },
                    { name: "NT-v2 500M", role: "1024-dim 6-mer & masked-LM", dot: "bg-bio" },
                    { name: "BGE-small-en-v1.5", role: "384-dim dense text embeddings", dot: "bg-brand" },
                    { name: "RRF + BGE-reranker-base", role: "Hybrid fusion & reranking", dot: "bg-neural" },
                    { name: "Qwen3-4B", role: "Report synthesis LLM (0.6B baseline)", dot: "bg-warning" },
                  ],
                },
                {
                  group: "Bioinformatics & Databases",
                  items: [
                    { name: "BLASTn · Taxonomy LCA", role: "NCBI core_nt megablast species ID", dot: "bg-bio" },
                    { name: "EBI HMMER · UniProtKB", role: "6-frame ORF protein, domain & GO", dot: "bg-bio" },
                    { name: "VEP · ClinVar · gnomAD", role: "Variant facts (+ AlphaGenome v2 opt.)", dot: "bg-bio" },
                    { name: "ABO / RhD Blood Group", role: "Ensembl-verified & ISBT gene panel", dot: "bg-brand" },
                    { name: "Europe PMC", role: "Open-access literature ingestion", dot: "bg-neural" },
                  ],
                },
                {
                  group: "Platform & Infra",
                  items: [
                    { name: "PostgreSQL + pgvector", role: "FTS, vectors & LangGraph checkpoints", dot: "bg-brand" },
                    { name: "Cloudflare Edge · Queues · R2", role: "Gateway, async jobs & archive", dot: "bg-brand" },
                    { name: "Modal L4 GPU · FastAPI", role: "Scale-to-zero API & worker", dot: "bg-warning" },
                  ],
                },
              ].map((section) => (
                <div key={section.group} className="space-y-1.5">
                  <p className="font-mono text-[0.6rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                    {section.group}
                  </p>
                  <ul className="space-y-1.5">
                    {section.items.map((mod) => (
                      <li
                        key={mod.name}
                        className="flex items-center gap-2.5 rounded-xl border border-line-subtle bg-surface-subtle/60 px-3 py-2"
                      >
                        <span className={`size-1.5 shrink-0 rounded-full ${mod.dot}`} aria-hidden="true" />
                        <div className="min-w-0">
                          <div className="truncate font-mono text-[0.72rem] font-semibold text-ink">
                            {mod.name}
                          </div>
                          <div className="truncate text-[0.66rem] text-ink-muted">{mod.role}</div>
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </div>

          <button
            type="button"
            onClick={() => onNavigate("knowledge")}
            className="bm-btn-secondary mt-5 w-full cursor-pointer rounded-xl py-2.5 text-xs font-medium"
          >
            Manage Literature &amp; Upload Papers →
          </button>
        </section>
      </div>
    </div>
  );
}
