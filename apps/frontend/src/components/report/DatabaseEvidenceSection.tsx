import type { CompareBlastResult, VariantDetail } from "../../api";

interface DatabaseEvidenceSectionProps {
  blast?: CompareBlastResult | null;
  variants: VariantDetail[];
}

function formatOneInN(af: number): string {
  if (af <= 0) return "absent in observed cohort";
  if (af >= 0.01) return `~${(af * 100).toFixed(2)}% (common)`;
  const oneIn = Math.round(1 / af);
  return `~1 in ${oneIn.toLocaleString()} alleles`;
}

function impactBadge(impact?: string | null): string {
  const up = (impact ?? "").toUpperCase();
  if (up === "HIGH") return "border-danger-border bg-danger-soft text-danger";
  if (up === "MODERATE") return "border-warning-border bg-warning-soft text-warning";
  if (up === "LOW") return "border-verified-border bg-verified-soft text-verified";
  return "border-line bg-surface-muted text-ink-muted";
}

function clinvarBadge(sig?: string): string {
  const s = (sig ?? "").toLowerCase();
  if (s.includes("conflict")) return "border-warning-border bg-warning-soft text-warning";
  if (s.includes("pathogenic") && !s.includes("likely benign"))
    return "border-danger-border bg-danger-soft text-danger";
  if (s.includes("benign")) return "border-verified-border bg-verified-soft text-verified";
  return "border-brand-soft-border bg-brand-soft text-brand-ink";
}

function renderStars(count = 0): string {
  const clamped = Math.max(0, Math.min(4, count));
  return "★".repeat(clamped) + "☆".repeat(4 - clamped);
}

export function DatabaseEvidenceSection({ blast, variants }: DatabaseEvidenceSectionProps) {
  const hit = blast?.status === "matched" ? blast.top_confident_hit : null;
  const clinvarList = variants.filter((v) => v.source_name === "ClinVar" && v.status === "annotated");
  const gnomadList = variants.filter((v) => v.source_name === "gnomAD" && v.status === "annotated");
  const alphagenomeList = variants.filter(
    (v) => v.source_name === "AlphaGenome API (v2)" && v.status === "annotated",
  );
  const vepList = variants.filter(
    (v) =>
      v.status === "annotated" &&
      v.source_name !== "ClinVar" &&
      v.source_name !== "gnomAD" &&
      v.source_name !== "AlphaGenome API (v2)",
  );

  const hasAny =
    Boolean(blast) ||
    clinvarList.length > 0 ||
    gnomadList.length > 0 ||
    alphagenomeList.length > 0 ||
    vepList.length > 0;

  if (!hasAny) return null;

  return (
    <section id="sec-databases" className="scroll-mt-24 space-y-4">
      <div>
        <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
          Primary External Databases
        </p>
        <h3 className="bm-display mt-0.5 text-lg font-bold tracking-tight text-ink">
          Verified Database Evidence
        </h3>
      </div>

      {/* NCBI BLASTn Card */}
      {blast && (
        <article className="bm-card break-inside-avoid rounded-2xl p-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="font-mono text-[0.64rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                NCBI BLASTn · {blast.database}
                {blast.database_version ? ` (${blast.database_version})` : ""}
              </p>
              <h4 className="bm-display mt-0.5 text-sm font-bold text-ink">
                {hit ? hit.title : `Status: ${blast.status.replace(/_/g, " ")}`}
              </h4>
            </div>
            {hit ? (
              <a
                href={`https://www.ncbi.nlm.nih.gov/nuccore/${encodeURIComponent(hit.accession)}`}
                target="_blank"
                rel="noreferrer"
                className="rounded-md border border-bio-border bg-bio-soft px-2.5 py-1 font-mono text-xs font-semibold text-bio-ink hover:underline"
              >
                {hit.accession} ↗
              </a>
            ) : (
              <span className="rounded-full border border-warning-border bg-warning-soft px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold text-warning">
                No confident match
              </span>
            )}
          </div>

          {hit ? (
            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 p-3">
                <div className="flex justify-between font-mono text-[0.68rem]">
                  <span className="text-ink-muted">Identity</span>
                  <span className="bm-tabular font-bold text-ink">{hit.identity_pct.toFixed(1)}%</span>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-surface-muted">
                  <div className="h-full rounded-full bg-bio" style={{ width: `${Math.min(100, hit.identity_pct)}%` }} />
                </div>
              </div>
              <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 p-3">
                <div className="flex justify-between font-mono text-[0.68rem]">
                  <span className="text-ink-muted">Query Coverage</span>
                  <span className="bm-tabular font-bold text-ink">{hit.coverage_pct.toFixed(1)}%</span>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-surface-muted">
                  <div className="h-full rounded-full bg-brand" style={{ width: `${Math.min(100, hit.coverage_pct)}%` }} />
                </div>
              </div>
              <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 p-3">
                <p className="font-mono text-[0.62rem] uppercase text-ink-muted">E-value</p>
                <p className="bm-tabular mt-0.5 font-mono text-sm font-bold text-ink">
                  {hit.evalue < 0.001 ? hit.evalue.toExponential(2) : hit.evalue.toFixed(4)}
                </p>
              </div>
              <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 p-3">
                <p className="font-mono text-[0.62rem] uppercase text-ink-muted">Strand</p>
                <p className="mt-0.5 font-mono text-sm font-bold text-ink">
                  {hit.strand === "+" ? "Forward (+)" : hit.strand === "-" ? "Reverse (−)" : hit.strand}
                </p>
              </div>
            </div>
          ) : (
            <p className="mt-2.5 text-xs leading-relaxed text-ink-secondary">{blast.note}</p>
          )}
        </article>
      )}

      {/* ClinVar & gnomAD Cards */}
      {(clinvarList.length > 0 || gnomadList.length > 0) && (
        <div className={`grid gap-4 ${clinvarList.length > 0 && gnomadList.length > 0 ? "lg:grid-cols-2" : ""}`}>
          {clinvarList.map((cv, idx) => (
            <article key={`clinvar-${idx}`} className="bm-card break-inside-avoid space-y-3 rounded-2xl p-5">
              <div className="flex items-center justify-between gap-2">
                <p className="font-mono text-[0.64rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                  ClinVar · {cv.genome_assembly}
                </p>
                {cv.has_conflicting_clinical_records && (
                  <span className="rounded-full border border-warning-border bg-warning-soft px-2 py-0.5 font-mono text-[0.62rem] font-semibold text-warning">
                    ⚠ Conflicting
                  </span>
                )}
              </div>
              <div className="space-y-3">
                {(cv.clinvar_records ?? []).map((rec, rIdx) => (
                  <div
                    key={rec.accession || rec.variation_id || rIdx}
                    className="rounded-xl border border-line-subtle bg-surface-subtle/50 p-3.5"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-mono text-xs font-bold text-ink">
                          {rec.accession || rec.variation_id}
                          {rec.genes && rec.genes.length > 0 ? ` · ${rec.genes.join(", ")}` : ""}
                        </p>
                        <p className="mt-0.5 font-mono text-xs tracking-wider text-warning" title={`${rec.review_stars ?? 0} of 4 review stars`}>
                          {renderStars(rec.review_stars ?? 0)}{" "}
                          <span className="text-[0.65rem] text-ink-muted">({rec.review_stars ?? 0}/4 stars)</span>
                        </p>
                      </div>
                      <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[0.64rem] font-semibold ${clinvarBadge(rec.clinical_significance)}`}>
                        {rec.clinical_significance || "Not reported"}
                      </span>
                    </div>
                    {rec.review_status && (
                      <p className="mt-1.5 text-[0.72rem] text-ink-secondary">{rec.review_status}</p>
                    )}
                    {rec.traits && rec.traits.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {rec.traits.map((t) => (
                          <span key={t} className="rounded-md bg-surface-muted px-2 py-0.5 text-[0.66rem] text-ink-secondary">
                            {t}
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[0.66rem] text-ink-muted">
                      <span>Last evaluated: {rec.last_evaluated || "Unknown"}</span>
                      {rec.source_url && (
                        <a
                          href={rec.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="font-mono text-brand-ink hover:underline"
                        >
                          ClinVar record ↗
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </article>
          ))}

          {gnomadList.map((gn, idx) => {
            const pops = (gn.populations ?? []).filter(
              (p) => typeof p.allele_frequency === "number",
            );
            const maxAf = Math.max(0.00001, ...pops.map((p) => p.allele_frequency ?? 0));
            return (
              <article key={`gnomad-${idx}`} className="bm-card break-inside-avoid space-y-3 rounded-2xl p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-mono text-[0.64rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                    gnomAD · {gn.dataset} ({gn.genome_assembly})
                  </p>
                  {gn.source_url && (
                    <a
                      href={gn.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono text-[0.66rem] text-brand-ink hover:underline"
                    >
                      Open gnomAD ↗
                    </a>
                  )}
                </div>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                  <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 p-3">
                    <p className="font-mono text-[0.6rem] uppercase text-ink-muted">Overall AF</p>
                    <p className="bm-tabular mt-0.5 font-mono text-sm font-bold text-ink">
                      {typeof gn.allele_frequency === "number"
                        ? gn.allele_frequency.toExponential(2)
                        : "—"}
                    </p>
                    <p className="text-[0.65rem] text-ink-muted">
                      {typeof gn.allele_frequency === "number"
                        ? formatOneInN(gn.allele_frequency)
                        : "Not reported"}
                    </p>
                  </div>
                  <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 p-3">
                    <p className="font-mono text-[0.6rem] uppercase text-ink-muted">AC / AN</p>
                    <p className="bm-tabular mt-0.5 font-mono text-sm font-bold text-ink">
                      {gn.allele_count ?? "—"} / {gn.allele_number?.toLocaleString() ?? "—"}
                    </p>
                    <p className="text-[0.65rem] text-ink-muted">Observed chromosomes</p>
                  </div>
                  <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 p-3">
                    <p className="font-mono text-[0.6rem] uppercase text-ink-muted">Homozygotes</p>
                    <p className="bm-tabular mt-0.5 font-mono text-sm font-bold text-ink">
                      {gn.homozygote_count ?? "—"}
                    </p>
                    <p className="text-[0.65rem] text-ink-muted">
                      {gn.exome_af !== null && gn.exome_af !== undefined
                        ? `Exome ${gn.exome_af.toExponential(1)}`
                        : "Combined"}
                    </p>
                  </div>
                </div>
                {pops.length > 0 && (
                  <div className="space-y-1.5">
                    <p className="font-mono text-[0.62rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
                      Ancestry / Population Breakdown
                    </p>
                    {pops.slice(0, 6).map((p) => {
                      const pct = Math.min(100, ((p.allele_frequency ?? 0) / maxAf) * 100);
                      return (
                        <div key={p.population_id} className="grid grid-cols-12 items-center gap-2 text-xs">
                          <span className="col-span-3 truncate font-mono uppercase text-ink-secondary">
                            {p.population_id}
                          </span>
                          <div className="col-span-6 h-1.5 overflow-hidden rounded-full bg-surface-muted">
                            <div className="h-full rounded-full bg-brand" style={{ width: `${Math.max(2, pct)}%` }} />
                          </div>
                          <span className="bm-tabular col-span-3 text-right font-mono text-[0.68rem] text-ink">
                            {(p.allele_frequency ?? 0).toExponential(2)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                )}
                <p className="text-[0.68rem] text-ink-muted">
                  Population rarity alone does not prove pathogenicity.
                </p>
              </article>
            );
          })}
        </div>
      )}

      {/* Ensembl VEP Transcript Consequences Table */}
      {vepList.map((vep, idx) => (
        <article key={`vep-${idx}`} className="bm-card break-inside-avoid rounded-2xl p-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="font-mono text-[0.64rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                {vep.source_name || "Ensembl VEP"} · {vep.genome_assembly}
              </p>
              <h4 className="bm-display mt-0.5 text-sm font-bold text-ink">
                {vep.input_identifier}
                {vep.most_severe_consequence ? ` — ${vep.most_severe_consequence.replace(/_/g, " ")}` : ""}
              </h4>
            </div>
            {vep.source_url && (
              <a
                href={vep.source_url}
                target="_blank"
                rel="noreferrer"
                className="font-mono text-xs text-brand-ink hover:underline"
              >
                Source JSON ↗
              </a>
            )}
          </div>
          {vep.transcript_consequences && vep.transcript_consequences.length > 0 && (
            <div className="mt-3 overflow-x-auto rounded-xl border border-line-subtle">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="bg-surface-subtle font-mono text-[0.62rem] uppercase text-ink-muted">
                  <tr>
                    <th className="px-3 py-2">Gene</th>
                    <th className="px-3 py-2">Transcript</th>
                    <th className="px-3 py-2">Consequence</th>
                    <th className="px-3 py-2">Impact</th>
                    <th className="px-3 py-2">HGVS c. / p.</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line-subtle text-ink-secondary">
                  {vep.transcript_consequences.slice(0, 10).map((tc, tIdx) => (
                    <tr key={`${tc.transcript_id}-${tIdx}`}>
                      <td className="px-3 py-2 font-semibold text-ink">{tc.gene_symbol || "—"}</td>
                      <td className="px-3 py-2 font-mono">{tc.transcript_id || "—"}</td>
                      <td className="px-3 py-2">
                        {(tc.consequence_terms ?? []).map((t) => t.replace(/_/g, " ")).join(", ") || "—"}
                      </td>
                      <td className="px-3 py-2">
                        <span className={`rounded-full border px-2 py-0.5 font-mono text-[0.62rem] font-semibold ${impactBadge(tc.impact)}`}>
                          {tc.impact || "—"}
                        </span>
                      </td>
                      <td className="px-3 py-2 font-mono text-[0.68rem]">
                        {[tc.hgvsc, tc.hgvsp].filter(Boolean).join(" / ") || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </article>
      ))}

      {/* AlphaGenome v2 Regulatory Signals */}
      {alphagenomeList.map((ag, idx) => {
        const scores = [...(ag.scores ?? [])]
          .filter((s) => typeof s.raw_score === "number")
          .sort((a, b) => Math.abs(b.raw_score ?? 0) - Math.abs(a.raw_score ?? 0))
          .slice(0, 8);
        const maxAbs = Math.max(0.1, ...scores.map((s) => Math.abs(s.raw_score ?? 0)));
        return (
          <article key={`ag-${idx}`} className="bm-card break-inside-avoid space-y-3 rounded-2xl p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-mono text-[0.64rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                AlphaGenome API (v2) · {ag.genome_assembly} · {ag.input_identifier}
              </p>
              <a
                href="https://alphagenome.google/terms"
                target="_blank"
                rel="noreferrer"
                className="font-mono text-[0.65rem] text-ink-muted hover:underline"
              >
                Non-commercial research terms ↗
              </a>
            </div>
            <div className="space-y-2">
              {scores.map((s, sIdx) => {
                const raw = s.raw_score ?? 0;
                const wPct = (Math.abs(raw) / maxAbs) * 50;
                const neg = raw < 0;
                return (
                  <div key={sIdx} className="grid grid-cols-12 items-center gap-2 text-xs">
                    <div className="col-span-4 truncate">
                      <span className="font-semibold text-ink">
                        {s.gene_name || s.gene_id || "Locus"}
                      </span>
                      <span className="ml-1.5 font-mono text-[0.62rem] text-ink-muted">
                        {s.output_type || "RNA_SEQ"}
                      </span>
                    </div>
                    <div className="relative col-span-6 h-2 overflow-hidden rounded-full bg-surface-muted">
                      <div className="absolute inset-y-0 left-1/2 w-px bg-line-input" aria-hidden="true" />
                      <div
                        className={`absolute inset-y-0 rounded-full ${neg ? "bg-danger" : "bg-bio"}`}
                        style={{
                          left: neg ? `${50 - wPct}%` : "50%",
                          width: `${Math.max(2, wPct)}%`,
                        }}
                      />
                    </div>
                    <span className="bm-tabular col-span-2 text-right font-mono text-[0.7rem] text-ink">
                      {raw >= 0 ? "+" : ""}
                      {raw.toFixed(4)}
                    </span>
                  </div>
                );
              })}
            </div>
          </article>
        );
      })}
    </section>
  );
}
