import type {
  DnaModelSummary,
  EmbeddingStats,
  MaskedLmSignal,
  ModelConsensus,
  VariantPerturbation,
} from "../../api";

interface ModelInsightsSectionProps {
  modelInsights?: {
    dnabert2?: DnaModelSummary | null;
    nucleotide_transformer?: DnaModelSummary | null;
    consensus?: ModelConsensus | null;
  } | null;
  computedResults: string[];
}

function shiftBadgeClass(tier: string): string {
  const lower = tier.toLowerCase();
  if (lower.includes("strong")) return "border-danger-border bg-danger-soft text-danger";
  if (lower.includes("moderate")) return "border-warning-border bg-warning-soft text-warning";
  return "border-verified-border bg-verified-soft text-verified";
}

function mlmBadgeClass(tier: string): string {
  const lower = tier.toLowerCase();
  if (lower.includes("strongly disfavored")) return "border-danger-border bg-danger-soft text-danger";
  if (lower.includes("moderately disfavored")) return "border-warning-border bg-warning-soft text-warning";
  return "border-verified-border bg-verified-soft text-verified";
}

function StatTile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 px-3 py-2.5">
      <p className="font-mono text-[0.62rem] uppercase tracking-[0.09em] text-ink-muted">{label}</p>
      <p className="bm-tabular mt-0.5 font-mono text-sm font-semibold text-ink">{value}</p>
      {hint && <p className="mt-0.5 text-[0.68rem] text-ink-muted">{hint}</p>}
    </div>
  );
}

function EmbeddingTelemetryGrid({ stats }: { stats: EmbeddingStats }) {
  const barPct = Math.min(100, Math.max(4, stats.top_10_energy_pct));
  return (
    <div className="space-y-2.5">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <StatTile label="L2 Norm" value={stats.l2_norm.toFixed(2)} hint="Vector magnitude" />
        <StatTile
          label="Active Dims"
          value={`${stats.active_dims_pct.toFixed(1)}%`}
          hint={`${stats.active_dims} / ${stats.dim}`}
        />
        <StatTile
          label="Top-10 Energy"
          value={`${stats.top_10_energy_pct.toFixed(1)}%`}
          hint={`${stats.concentration_ratio}× uniform`}
        />
        <StatTile
          label="Spread (σ)"
          value={stats.std.toFixed(3)}
          hint={`μ = ${stats.mean.toFixed(4)}`}
        />
      </div>
      <div className="rounded-xl border border-line-subtle bg-surface-subtle/40 px-3 py-2">
        <div className="flex items-center justify-between text-[0.7rem]">
          <span className="font-medium text-ink">{stats.signal_shape}</span>
          <span className="bm-tabular font-mono text-ink-muted">
            Top-10 dims hold {stats.top_10_energy_pct.toFixed(1)}% of energy
          </span>
        </div>
        <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-surface-muted">
          <div
            className="h-full rounded-full bg-brand"
            style={{ width: `${barPct}%` }}
          />
        </div>
        <p className="mt-1.5 text-[0.72rem] leading-relaxed text-ink-muted">{stats.shape_note}</p>
      </div>
    </div>
  );
}

function PerturbationPanel({ data }: { data: VariantPerturbation }) {
  const pct = Math.min(100, Math.max(3, data.relative_l2_pct));
  return (
    <div className="rounded-xl border border-line bg-surface-subtle/70 p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-mono text-[0.62rem] font-semibold uppercase tracking-[0.1em] text-ink-muted">
            In-Silico Variant Shift ({data.ref_base}&gt;{data.alt_base}
            {data.position_in_seq ? ` @ pos ${data.position_in_seq}` : ""})
          </p>
          {data.genomic_label && (
            <p className="font-mono text-[0.7rem] text-ink-secondary">{data.genomic_label}</p>
          )}
        </div>
        <span
          className={`rounded-full border px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold ${shiftBadgeClass(
            data.shift_tier,
          )}`}
        >
          {data.shift_tier}
        </span>
      </div>
      <div className="mt-2.5 grid grid-cols-3 gap-2 text-center font-mono text-xs">
        <div className="rounded-lg bg-surface-muted/70 px-2 py-1.5">
          <span className="block text-[0.6rem] text-ink-muted">Cos Dist</span>
          <span className="bm-tabular font-semibold text-ink">{data.cosine_distance.toFixed(5)}</span>
        </div>
        <div className="rounded-lg bg-surface-muted/70 px-2 py-1.5">
          <span className="block text-[0.6rem] text-ink-muted">L2 Delta</span>
          <span className="bm-tabular font-semibold text-ink">{data.l2_distance.toFixed(3)}</span>
        </div>
        <div className="rounded-lg bg-surface-muted/70 px-2 py-1.5">
          <span className="block text-[0.6rem] text-ink-muted">Rel. Shift</span>
          <span className="bm-tabular font-semibold text-ink">{data.relative_l2_pct.toFixed(1)}%</span>
        </div>
      </div>
      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-surface-muted">
        <div className="h-full rounded-full bg-bio" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-2 text-xs leading-relaxed text-ink-secondary">{data.interpretation}</p>
    </div>
  );
}

function MaskedLmPanel({ data }: { data: MaskedLmSignal }) {
  // Clamp ΔLLR to [-4, +4] for diverging visual meter
  const clamped = Math.max(-4, Math.min(4, data.llr_alt_minus_ref));
  const widthPct = Math.abs(clamped) / 4 * 50;
  const isNeg = clamped < 0;

  return (
    <div className="rounded-xl border border-line bg-surface-subtle/70 p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-mono text-[0.62rem] font-semibold uppercase tracking-[0.1em] text-ink-muted">
          Masked-LM Evolutionary Signal (ΔLLR)
        </p>
        <span
          className={`rounded-full border px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold ${mlmBadgeClass(
            data.constraint_tier,
          )}`}
        >
          {data.constraint_tier}
        </span>
      </div>
      <div className="mt-2.5 flex items-baseline justify-between font-mono text-xs">
        <span className="bm-tabular text-lg font-bold text-ink">
          {data.llr_alt_minus_ref >= 0 ? "+" : ""}
          {data.llr_alt_minus_ref.toFixed(3)}
        </span>
        <span className="bm-tabular text-ink-muted">
          log P(REF) {data.ref_log_prob.toFixed(2)} · log P(ALT) {data.alt_log_prob.toFixed(2)}
        </span>
      </div>
      <div className="relative mt-2 h-2 w-full overflow-hidden rounded-full bg-surface-muted">
        <div className="absolute inset-y-0 left-1/2 w-px bg-line-input" aria-hidden="true" />
        <div
          className={`absolute inset-y-0 rounded-full ${isNeg ? "bg-danger" : "bg-bio"}`}
          style={{
            left: isNeg ? `${50 - widthPct}%` : "50%",
            width: `${Math.max(2, widthPct)}%`,
          }}
        />
      </div>
      <div className="mt-1 flex justify-between font-mono text-[0.6rem] text-ink-muted">
        <span>← Disfavored / Constrained</span>
        <span>0 (Neutral)</span>
        <span>Favored →</span>
      </div>
      <p className="mt-2 text-xs leading-relaxed text-ink-secondary">{data.interpretation}</p>
    </div>
  );
}

function DnaBertCard({ data }: { data: DnaModelSummary }) {
  const tokRatio = data.bp_per_token;
  // Map typical BPE compression (2..8 bp/token) to meter
  const tokBarPct = tokRatio ? Math.min(100, Math.max(8, ((tokRatio - 2) / 6) * 100)) : 0;

  return (
    <article className="bm-card flex flex-col gap-4 rounded-2xl p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <span aria-hidden="true" className="size-2 rounded-full bg-neural" />
            <p className="font-mono text-[0.65rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
              DNABERT-2 · 117M · {data.embedding_dim}-dim
            </p>
          </div>
          <h4 className="bm-display mt-1 text-base font-bold text-ink">
            {data.headline || "Sequence Grammar & Context Encoded"}
          </h4>
        </div>
        <span className="bm-tabular rounded-md border border-line bg-surface-muted px-2 py-0.5 font-mono text-[0.65rem] text-ink-secondary">
          {data.window_count ?? 1} window{(data.window_count ?? 1) === 1 ? "" : "s"}
        </span>
      </div>

      {/* Optional LoRA promoter probability meter */}
      {data.promoter_prediction && (
        <div className="rounded-xl border border-bio-border bg-bio-soft/60 p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-mono text-[0.62rem] font-semibold uppercase tracking-[0.1em] text-bio-ink">
              Promoter-Like Classifier (LoRA · promoter_all)
            </p>
            <span className="bm-tabular font-mono text-sm font-bold text-bio-ink">
              {(data.promoter_prediction.promoter_probability * 100).toFixed(1)}%
            </span>
          </div>
          <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-surface-muted">
            <div
              className="h-full rounded-full bg-bio"
              style={{ width: `${Math.min(100, data.promoter_prediction.promoter_probability * 100)}%` }}
            />
          </div>
          <p className="mt-1.5 text-[0.72rem] text-ink-secondary">
            {data.promoter_prediction.confidence_tier} · Held-out benchmark AUROC{" "}
            {data.promoter_prediction.model_auroc.toFixed(4)}, MCC{" "}
            {data.promoter_prediction.model_mcc.toFixed(4)} (research signal only).
          </p>
        </div>
      )}

      {/* BPE Tokenization Grammar */}
      {tokRatio !== null && tokRatio !== undefined && (
        <div className="rounded-xl border border-line-subtle bg-surface-subtle/50 p-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="text-xs font-semibold text-ink">
              BPE Tokenization Grammar — {data.tokenization_label}
            </span>
            <span className="bm-tabular font-mono text-xs text-ink-secondary">
              {tokRatio.toFixed(2)} bp / token ({data.total_tokens ?? "—"} tok)
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-surface-muted">
            <div className="h-full rounded-full bg-brand" style={{ width: `${tokBarPct}%` }} />
          </div>
          <div className="mt-1 flex justify-between font-mono text-[0.6rem] text-ink-muted">
            <span>Rare / atypical k-mers</span>
            <span>Normal (~4–5)</span>
            <span>Repetitive / common →</span>
          </div>
          {data.tokenization_explanation && (
            <p className="mt-2 text-xs leading-relaxed text-ink-secondary">
              {data.tokenization_explanation}
            </p>
          )}
        </div>
      )}

      {data.variant_perturbation && <PerturbationPanel data={data.variant_perturbation} />}

      {data.embedding_stats && <EmbeddingTelemetryGrid stats={data.embedding_stats} />}

      {/* Multi-window homogeneity table */}
      {data.window_profile && data.window_profile.length > 1 && (
        <div className="space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-ink">Window-by-Window Consistency</span>
            <span className="rounded-full border border-line bg-surface-muted px-2 py-0.5 font-mono text-[0.62rem] text-ink-secondary">
              {data.window_consistency_label}
            </span>
          </div>
          <div className="overflow-x-auto rounded-xl border border-line-subtle">
            <table className="w-full border-collapse text-left font-mono text-[0.7rem]">
              <thead className="bg-surface-subtle text-[0.62rem] uppercase text-ink-muted">
                <tr>
                  <th className="px-2.5 py-2">Win</th>
                  <th className="px-2.5 py-2">Coords</th>
                  <th className="px-2.5 py-2 text-right">Tokens</th>
                  <th className="px-2.5 py-2 text-right">GC%</th>
                  <th className="px-2.5 py-2 text-right">Cos→Mean</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle text-ink-secondary">
                {data.window_profile.map((w) => (
                  <tr
                    key={w.window_index}
                    className={w.is_outlier ? "bg-warning-soft/50 text-ink" : undefined}
                  >
                    <td className="px-2.5 py-1.5">#{w.window_index + 1}</td>
                    <td className="bm-tabular px-2.5 py-1.5">
                      {w.start_pos.toLocaleString()}–{w.end_pos.toLocaleString()}
                    </td>
                    <td className="bm-tabular px-2.5 py-1.5 text-right">{w.token_count}</td>
                    <td className="bm-tabular px-2.5 py-1.5 text-right">{w.gc_pct.toFixed(1)}%</td>
                    <td className="bm-tabular px-2.5 py-1.5 text-right">
                      {w.cosine_to_mean !== null ? w.cosine_to_mean.toFixed(3) : "—"}
                      {w.is_outlier ? " ⚠" : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {data.plain_language_findings && data.plain_language_findings.length > 0 && (
        <ul className="list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-ink-secondary marker:text-brand">
          {data.plain_language_findings.map((f, i) => (
            <li key={i}>{f}</li>
          ))}
        </ul>
      )}
    </article>
  );
}

function Nt500mCard({ data }: { data: DnaModelSummary }) {
  const cov = data.context_coverage_pct ?? 100;
  const maxTok = data.max_tokens_capacity ?? 1000;
  const tok = data.token_count ?? 0;

  return (
    <article className="bm-card flex flex-col gap-4 rounded-2xl p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <span aria-hidden="true" className="size-2 rounded-full bg-bio" />
            <p className="font-mono text-[0.65rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
              Nucleotide Transformer v2 · 500M · {data.embedding_dim}-dim
            </p>
          </div>
          <h4 className="bm-display mt-1 text-base font-bold text-ink">
            {data.headline || "Multi-Species 6-mer Context Encoded"}
          </h4>
        </div>
        <span
          className={`bm-tabular rounded-md border px-2 py-0.5 font-mono text-[0.65rem] ${
            data.truncated
              ? "border-warning-border bg-warning-soft text-warning"
              : "border-verified-border bg-verified-soft text-verified"
          }`}
        >
          {data.truncated ? `Truncated · ${cov.toFixed(0)}%` : "100% covered"}
        </span>
      </div>

      {/* 6-mer Token Window Capacity */}
      <div className="rounded-xl border border-line-subtle bg-surface-subtle/50 p-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <span className="text-xs font-semibold text-ink">
            {data.tokenization_scheme || "Fixed 6-mer multi-species vocabulary"}
          </span>
          <span className="bm-tabular font-mono text-xs text-ink-secondary">
            {tok} / {maxTok} tokens ({cov.toFixed(0)}% seq)
          </span>
        </div>
        <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-surface-muted">
          <div
            className="h-full rounded-full bg-bio"
            style={{ width: `${Math.min(100, Math.max(4, (tok / maxTok) * 100))}%` }}
          />
        </div>
        {data.tokenization_explanation && (
          <p className="mt-2 text-xs leading-relaxed text-ink-secondary">
            {data.tokenization_explanation}
          </p>
        )}
      </div>

      {data.masked_lm_signal && <MaskedLmPanel data={data.masked_lm_signal} />}

      {data.variant_perturbation && <PerturbationPanel data={data.variant_perturbation} />}

      {data.embedding_stats && <EmbeddingTelemetryGrid stats={data.embedding_stats} />}

      {data.plain_language_findings && data.plain_language_findings.length > 0 && (
        <ul className="list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-ink-secondary marker:text-bio">
          {data.plain_language_findings.map((f, i) => (
            <li key={i}>{f}</li>
          ))}
        </ul>
      )}
    </article>
  );
}

/** Parses older saved report strings so legacy runs still display rich model cards. */
function LegacyModelFallback({ computedResults }: { computedResults: string[] }) {
  const dnaLine = computedResults.find((c) => /DNABERT-2/i.test(c));
  const ntLine = computedResults.find((c) => /Nucleotide Transformer/i.test(c));
  if (!dnaLine && !ntLine) return null;

  const extractNum = (line: string, rx: RegExp) => line.match(rx)?.[1] ?? null;

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {dnaLine && (
        <article className="bm-card space-y-3 rounded-2xl p-5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span aria-hidden="true" className="size-2 rounded-full bg-neural" />
              <h4 className="bm-display text-sm font-bold text-ink">DNABERT-2 (117M)</h4>
            </div>
            <span className="rounded-md bg-surface-muted px-2 py-0.5 font-mono text-[0.65rem] text-ink-muted">
              768-dim · BPE
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <StatTile
              label="Sequence Length"
              value={`${extractNum(dnaLine, /(\d+)\s+nucleotides?/i) ?? "—"} bp`}
            />
            <StatTile
              label="Token-Safe Windows"
              value={extractNum(dnaLine, /across\s+(\d+)\s+token-safe/i) ?? "1"}
            />
          </div>
          <p className="text-xs leading-relaxed text-ink-secondary">
            Encoded variable-length BPE DNA motifs into a 768-dimensional semantic representation.
            This older report was generated before signal telemetry translation was enabled —{" "}
            <strong className="text-ink">re-run this query</strong> to unlock BPE grammar ratio,
            latent energy shape, sequence motif/ORF scans, and (in Combined mode) REF→ALT shift
            analysis.
          </p>
        </article>
      )}
      {ntLine && (
        <article className="bm-card space-y-3 rounded-2xl p-5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span aria-hidden="true" className="size-2 rounded-full bg-bio" />
              <h4 className="bm-display text-sm font-bold text-ink">
                Nucleotide Transformer v2 (500M)
              </h4>
            </div>
            <span className="rounded-md bg-surface-muted px-2 py-0.5 font-mono text-[0.65rem] text-ink-muted">
              1024-dim · 6-mer
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <StatTile
              label="6-mer Tokens"
              value={`${extractNum(ntLine, /encoded\s+(\d+)\s+tokens?/i) ?? "—"} / 1000`}
            />
            <StatTile
              label="Window Status"
              value={/truncated/i.test(ntLine) ? "Truncated" : "Full context"}
            />
          </div>
          <p className="text-xs leading-relaxed text-ink-secondary">
            Encoded fixed 6-mer multi-species DNA tokens into a 1024-dimensional representation.
            <strong className="text-ink"> Re-run this query</strong> to unlock full coverage
            metrics, latent dispersion stats, and (in Combined mode) masked-LM evolutionary log-odds
            (ΔLLR) scoring.
          </p>
        </article>
      )}
    </div>
  );
}

export function ModelInsightsSection({ modelInsights, computedResults }: ModelInsightsSectionProps) {
  const dna = modelInsights?.dnabert2 ?? null;
  const nt = modelInsights?.nucleotide_transformer ?? null;
  const consensus = modelInsights?.consensus ?? null;
  const hasLegacy = !dna && !nt && computedResults.some((c) => /DNABERT-2|Nucleotide Transformer/i.test(c));

  if (!dna && !nt && !hasLegacy) return null;

  return (
    <section id="sec-models" className="scroll-mt-24 space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
            Translated DNA Model Signals
          </p>
          <h3 className="bm-display mt-0.5 text-lg font-bold tracking-tight text-ink">
            AI Model Insights
          </h3>
        </div>
        {consensus && (
          <span className="rounded-full border border-brand-soft-border bg-brand-soft px-3 py-1 font-mono text-[0.66rem] font-semibold text-brand-ink">
            {consensus.agreement_status}
          </span>
        )}
      </div>

      {hasLegacy ? (
        <LegacyModelFallback computedResults={computedResults} />
      ) : (
        <div className={`grid gap-4 ${dna && nt ? "lg:grid-cols-2" : ""}`}>
          {dna && <DnaBertCard data={dna} />}
          {nt && <Nt500mCard data={nt} />}
        </div>
      )}

      {consensus && consensus.comparison_rows.length > 0 && (
        <div className="bm-card break-inside-avoid rounded-2xl p-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h4 className="bm-display text-sm font-semibold text-ink">
              Cross-Architecture Comparison
            </h4>
            <span className="font-mono text-[0.66rem] text-ink-muted">
              Separate vector spaces preserved
            </span>
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary">
            {consensus.agreement_note}
          </p>
          <div className="mt-3 overflow-x-auto rounded-xl border border-line-subtle">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="bg-surface-subtle font-mono text-[0.62rem] uppercase tracking-[0.06em] text-ink-muted">
                <tr>
                  <th className="px-3 py-2">Model</th>
                  <th className="px-3 py-2">Dim</th>
                  <th className="px-3 py-2">Tokenization</th>
                  <th className="px-3 py-2">Coverage</th>
                  <th className="px-3 py-2">Signal Shape</th>
                  <th className="px-3 py-2">Variant Shift</th>
                  <th className="px-3 py-2">Specialized Signal</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle text-ink-secondary">
                {consensus.comparison_rows.map((r) => (
                  <tr key={r.model_name}>
                    <td className="px-3 py-2 font-medium text-ink">{r.model_name}</td>
                    <td className="bm-tabular px-3 py-2 font-mono">{r.embedding_dim ?? "—"}</td>
                    <td className="px-3 py-2 font-mono">{r.tokenization}</td>
                    <td className="bm-tabular px-3 py-2 font-mono">{r.coverage}</td>
                    <td className="px-3 py-2">{r.signal_shape ?? "—"}</td>
                    <td className="px-3 py-2">{r.variant_shift ?? "—"}</td>
                    <td className="px-3 py-2 font-mono">{r.extra_signal}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2.5 text-[0.7rem] text-ink-muted">{consensus.space_separation_note}</p>
        </div>
      )}
    </section>
  );
}
