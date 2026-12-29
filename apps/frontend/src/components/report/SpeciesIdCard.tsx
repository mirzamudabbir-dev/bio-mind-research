import type { SpeciesIdentification } from "../../api";

const STATUS_META: Record<
  SpeciesIdentification["status"],
  { label: string; card: string; badge: string }
> = {
  confirmed_species: {
    label: "Confirmed Species",
    card: "border-verified-border bg-verified-soft/40",
    badge: "border-verified-border bg-verified-soft text-verified",
  },
  ambiguous_tie: {
    label: "Ambiguous Tie (LCA Reported)",
    card: "border-warning-border bg-warning-soft/40",
    badge: "border-warning-border bg-warning-soft text-warning",
  },
  genus_or_close_relative: {
    label: "Close Relative Only",
    card: "border-warning-border bg-warning-soft/40",
    badge: "border-warning-border bg-warning-soft text-warning",
  },
  unidentified: {
    label: "Unidentified",
    card: "border-line bg-surface",
    badge: "border-line bg-surface-muted text-ink-secondary",
  },
};

const CONF_BADGE: Record<SpeciesIdentification["confidence_level"], string> = {
  high: "border-verified-border bg-verified-soft text-verified",
  moderate: "border-brand-soft-border bg-brand-soft text-brand-ink",
  low: "border-warning-border bg-warning-soft text-warning",
  uncertain: "border-line bg-surface-muted text-ink-secondary",
};

function formatEvalue(val: number): string {
  if (!Number.isFinite(val)) return "—";
  if (val === 0) return "0";
  return val < 0.001 ? val.toExponential(1) : val.toFixed(4);
}

export function SpeciesIdCard({
  data,
  heading = "Species Identification",
  compact = false,
}: {
  data: SpeciesIdentification;
  heading?: string;
  compact?: boolean;
}) {
  const meta = STATUS_META[data.status] ?? STATUS_META.unidentified;
  const conc = data.concordance;
  const ucheck = data.user_organism_check;
  const showMismatch = ucheck.status === "mismatch";
  const showMatch = ucheck.status === "match" || ucheck.status === "consistent_with_tie";

  return (
    <section
      id={compact ? undefined : "sec-species"}
      className={`scroll-mt-24 break-inside-avoid rounded-2xl border p-5 ${meta.card}`}
    >
      {/* Top verdict row */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
            {heading} · BLASTn + Taxonomy LCA + Foundation Concordance
          </p>
          <div className="flex flex-wrap items-baseline gap-2.5">
            <h3 className="bm-display text-xl font-bold tracking-tight text-ink">
              {data.detected_name ? (
                <span className={data.detected_rank === "species" ? "italic" : ""}>
                  {data.detected_name}
                </span>
              ) : (
                "No confident species match"
              )}
            </h3>
            {data.common_name && (
              <span className="text-sm text-ink-secondary">({data.common_name})</span>
            )}
            {data.detected_taxid && (
              <a
                href={`https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id=${data.detected_taxid}`}
                target="_blank"
                rel="noopener noreferrer"
                className="font-mono text-[0.7rem] text-brand-ink underline decoration-brand-soft-border underline-offset-2 hover:text-brand"
              >
                taxid:{data.detected_taxid}
              </a>
            )}
          </div>
          {data.detected_rank && (
            <p className="font-mono text-[0.68rem] uppercase tracking-[0.06em] text-ink-muted">
              Rank: <span className="text-ink-secondary">{data.detected_rank}</span> · Source:{" "}
              <span className="text-ink-secondary">{data.taxonomy_source.replace(/_/g, " ")}</span>
              {data.database ? ` · DB: ${data.database}` : ""}
            </p>
          )}
        </div>

        <div className="flex flex-wrap gap-1.5">
          <span
            className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase ${meta.badge}`}
          >
            {meta.label}
          </span>
          <span
            className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase ${CONF_BADGE[data.confidence_level]}`}
          >
            {data.confidence_level} confidence
          </span>
        </div>
      </div>

      {/* 3-Method Concordance Strip */}
      <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2.5 text-xs">
        <span className="font-mono text-[0.64rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
          Method agreement:
        </span>
        <span
          className={`bm-tabular rounded-md border px-2 py-0.5 font-mono text-[0.68rem] font-semibold ${
            conc.status === "concordant"
              ? "border-verified-border bg-verified-soft text-verified"
              : conc.status === "tied_concordant"
                ? "border-brand-soft-border bg-brand-soft text-brand-ink"
                : conc.status === "discordant"
                  ? "border-warning-border bg-warning-soft text-warning"
                  : "border-line bg-surface-subtle text-ink-secondary"
          }`}
        >
          {conc.method_count > 0 ? `${conc.agreement_count}/${conc.method_count}` : "—"}{" "}
          {conc.status.replace(/_/g, " ")}
        </span>
        {conc.active_methods.map((m) => (
          <span
            key={m}
            className="rounded-md border border-line-subtle bg-surface-subtle px-2 py-0.5 font-mono text-[0.66rem] text-ink-secondary"
          >
            {m}
          </span>
        ))}
        <span className="text-[0.72rem] text-ink-muted">{conc.summary}</span>
      </div>

      {/* User-entered organism verification banner */}
      {ucheck.status !== "not_provided" && (
        <div
          className={`mt-3 rounded-xl border px-3.5 py-2 text-xs ${
            showMismatch
              ? "border-danger-border bg-danger-soft text-danger"
              : showMatch
                ? "border-verified-border bg-verified-soft text-verified"
                : "border-line bg-surface-subtle text-ink-secondary"
          }`}
        >
          <strong>User label check:</strong> {ucheck.message}
        </div>
      )}

      {/* NCBI Taxonomy Lineage Breadcrumb */}
      {data.lineage.length > 0 && (
        <div className="mt-3 rounded-xl border border-line-subtle bg-surface/80 px-3.5 py-2.5 text-xs">
          <span className="mr-2 font-mono text-[0.64rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
            Lineage:
          </span>
          <span className="leading-relaxed text-ink-secondary">
            {data.lineage.map((node, i) => (
              <span key={`${node.name}-${i}`}>
                {i > 0 && <span className="mx-1.5 text-ink-muted">›</span>}
                <span className={i === data.lineage.length - 1 ? "font-semibold text-ink" : ""}>
                  {node.name}
                </span>
              </span>
            ))}
          </span>
        </div>
      )}

      {/* Tied species alert */}
      {data.status === "ambiguous_tie" && data.tied_species.length > 1 && (
        <div className="mt-3 rounded-xl border border-warning-border bg-warning-soft/70 px-3.5 py-2.5 text-xs text-ink-secondary">
          <strong className="text-warning">Tied top species (within 2% of best BLAST bit score):</strong>{" "}
          {data.tied_species.map((s) => `${s.scientific_name} (${s.blast_identity_pct}%)`).join(" · ")}
        </div>
      )}

      {/* Candidate Species Evidence Table */}
      {data.candidates.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-line bg-surface">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-line bg-surface-subtle font-mono text-[0.63rem] uppercase tracking-[0.06em] text-ink-muted">
                <th className="py-2.5 pl-3 pr-3">Candidate Species</th>
                <th className="py-2.5 pr-3">Accession</th>
                <th className="py-2.5 pr-3 text-right">BLAST ID%</th>
                <th className="py-2.5 pr-3 text-right">Cov%</th>
                <th className="py-2.5 pr-3 text-right">E-value</th>
                <th className="py-2.5 pr-3 text-right">DNABERT-2 (768d)</th>
                <th className="py-2.5 pl-2 pr-3 text-right">NT-500M (1024d)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle text-ink-secondary">
              {data.candidates.map((cand) => (
                <tr
                  key={`${cand.accession}-${cand.blast_rank}`}
                  className={cand.is_tied_top ? "bg-brand-soft/30" : "hover:bg-surface-subtle/60"}
                >
                  <td className="py-2.5 pl-3 pr-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-semibold italic text-ink">{cand.scientific_name}</span>
                      {cand.is_tied_top && (
                        <span className="rounded bg-brand-soft px-1.5 py-0.5 font-mono text-[0.58rem] font-semibold uppercase text-brand-ink">
                          top
                        </span>
                      )}
                    </div>
                    {cand.common_name && (
                      <div className="text-[0.68rem] text-ink-muted">{cand.common_name}</div>
                    )}
                  </td>
                  <td className="py-2.5 pr-3 font-mono text-[0.68rem]">
                    <a
                      href={`https://www.ncbi.nlm.nih.gov/nuccore/${encodeURIComponent(cand.accession)}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-brand-ink hover:underline"
                    >
                      {cand.accession}
                    </a>
                    {cand.taxid && (
                      <div className="text-[0.62rem] text-ink-muted">taxid:{cand.taxid}</div>
                    )}
                  </td>
                  <td className="bm-tabular py-2.5 pr-3 text-right font-mono font-semibold text-ink">
                    {cand.blast_identity_pct.toFixed(2)}%
                    {cand.blast_rank === 1 && (
                      <span className="ml-1 text-[0.6rem] text-verified">#1</span>
                    )}
                  </td>
                  <td className="bm-tabular py-2.5 pr-3 text-right font-mono">
                    {cand.blast_coverage_pct.toFixed(1)}%
                  </td>
                  <td className="bm-tabular py-2.5 pr-3 text-right font-mono">
                    {formatEvalue(cand.blast_evalue)}
                  </td>
                  <td className="bm-tabular py-2.5 pr-3 text-right font-mono">
                    {cand.dnabert2_cosine !== null ? (
                      <span className={cand.dnabert2_rank === 1 ? "font-semibold text-ink" : ""}>
                        {cand.dnabert2_cosine.toFixed(4)}
                        {cand.dnabert2_rank === 1 && (
                          <span className="ml-1 text-[0.6rem] text-neural">#1</span>
                        )}
                      </span>
                    ) : (
                      <span className="text-ink-muted">—</span>
                    )}
                  </td>
                  <td className="bm-tabular py-2.5 pl-2 pr-3 text-right font-mono">
                    {cand.nt500m_cosine !== null ? (
                      <span className={cand.nt500m_rank === 1 ? "font-semibold text-ink" : ""}>
                        {cand.nt500m_cosine.toFixed(4)}
                        {cand.nt500m_rank === 1 && (
                          <span className="ml-1 text-[0.6rem] text-bio-ink">#1</span>
                        )}
                      </span>
                    ) : (
                      <span className="text-ink-muted">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Honest methodology disclaimer */}
      <p className="mt-3 text-[0.7rem] leading-relaxed text-ink-muted">
        <strong>How this works:</strong> {data.methodology_note}
      </p>
    </section>
  );
}
