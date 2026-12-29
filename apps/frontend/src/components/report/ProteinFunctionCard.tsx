import type { ProteinAnalysis, SpeciesPanelResult } from "../../api";

function formatEvalue(val: number): string {
  if (!Number.isFinite(val)) return "—";
  return val === 0 ? "0" : val < 0.001 ? val.toExponential(1) : val.toFixed(4);
}

const PANEL_STATUS_META: Record<string, { label: string; badge: string }> = {
  panel_match: {
    label: "Panel Match",
    badge: "border-verified-border bg-verified-soft text-verified",
  },
  ambiguous_panel_match: {
    label: "Near-Tie in Panel",
    badge: "border-warning-border bg-warning-soft text-warning",
  },
  out_of_panel: {
    label: "Out of Panel (Novel)",
    badge: "border-line bg-surface-muted text-ink-secondary",
  },
  panel_unavailable: {
    label: "Panel Unavailable",
    badge: "border-line bg-surface-muted text-ink-muted",
  },
};

export function ProteinFunctionCard({
  protein,
  speciesPanel,
}: {
  protein?: ProteinAnalysis | null;
  speciesPanel?: SpeciesPanelResult | null;
}) {
  if (!protein && !speciesPanel) return null;
  const best = protein?.status === "matched" ? protein.best_match : null;
  const panelMeta = speciesPanel
    ? PANEL_STATUS_META[speciesPanel.status] ?? PANEL_STATUS_META.panel_unavailable
    : null;

  return (
    <div id="sec-protein" className="scroll-mt-24 space-y-4">
      {/* DNABERT-S Curated Species Panel Card */}
      {speciesPanel && panelMeta && (
        <section className="bm-card break-inside-avoid rounded-2xl p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
                Instant Species Reference Panel · DNABERT-S (117M · 768-dim)
              </p>
              <h3 className="bm-display mt-1 text-lg font-bold tracking-tight text-ink">
                {speciesPanel.top_species ? (
                  <>
                    <span className="italic">{speciesPanel.top_species}</span>
                    {speciesPanel.top_common_name && (
                      <span className="ml-2 text-sm font-normal text-ink-secondary">
                        ({speciesPanel.top_common_name})
                      </span>
                    )}
                  </>
                ) : (
                  "No confident match inside curated panel"
                )}
              </h3>
              {speciesPanel.top_kingdom && (
                <p className="mt-0.5 font-mono text-[0.68rem] text-ink-muted">
                  {speciesPanel.top_kingdom}
                  {speciesPanel.top_similarity !== null && (
                    <> · top cosine {speciesPanel.top_similarity.toFixed(4)}</>
                  )}
                  {speciesPanel.margin_over_runner_up !== null && (
                    <> · margin +{speciesPanel.margin_over_runner_up.toFixed(4)}</>
                  )}
                </p>
              )}
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase ${panelMeta.badge}`}
            >
              {panelMeta.label}
            </span>
          </div>

          {speciesPanel.matches.length > 0 && (
            <div className="mt-4 space-y-2">
              {speciesPanel.matches.map((m, idx) => {
                const pct = Math.max(0, Math.min(100, m.similarity * 100));
                return (
                  <div
                    key={`${m.species}-${m.gene}-${idx}`}
                    className="grid grid-cols-[minmax(0,1fr)_8rem_4.5rem] items-center gap-3 rounded-lg border border-line-subtle bg-surface-subtle/60 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <span className="font-semibold italic text-ink">{m.species}</span>
                      {m.common_name && (
                        <span className="ml-1.5 text-ink-muted">({m.common_name})</span>
                      )}
                      <span className="ml-2 font-mono text-[0.65rem] text-ink-muted">
                        {m.gene} · {m.accession}
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-surface-muted">
                      <div
                        className={`h-full rounded-full ${
                          idx === 0 && speciesPanel.status === "panel_match"
                            ? "bg-verified"
                            : "bg-brand"
                        }`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                    <span className="bm-tabular text-right font-mono font-semibold text-ink">
                      {m.similarity.toFixed(4)}
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          <p className="mt-3 text-[0.7rem] leading-relaxed text-ink-muted">
            <strong>Scope note:</strong> {speciesPanel.scope_note}
          </p>
        </section>
      )}

      {/* Translated ORF -> UniProtKB/Swiss-Prot Protein Function Card */}
      {protein && (
        <section className="bm-card break-inside-avoid rounded-2xl p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
                Translated Protein &amp; Function · EBI HMMER + UniProtKB/Swiss-Prot
              </p>
              <h3 className="bm-display mt-1 text-lg font-bold tracking-tight text-ink">
                {best ? (
                  <>
                    {best.gene_symbols.length > 0 && (
                      <span className="mr-2 rounded-md border border-brand-soft-border bg-brand-soft px-2 py-0.5 font-mono text-sm font-bold text-brand-ink">
                        {best.gene_symbols[0]}
                      </span>
                    )}
                    {best.protein_name ?? best.entry_name ?? best.uniprot_accession}
                  </>
                ) : (
                  "No curated protein match found"
                )}
              </h3>
              {best && (
                <p className="mt-1 text-xs text-ink-secondary">
                  <span className="font-semibold italic text-ink">
                    {best.organism_name ?? "Unknown organism"}
                  </span>
                  {best.organism_common_name && ` (${best.organism_common_name})`}
                  {best.taxid && (
                    <>
                      {" "}
                      ·{" "}
                      <a
                        href={`https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id=${best.taxid}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-mono text-[0.7rem] text-brand-ink hover:underline"
                      >
                        taxid:{best.taxid}
                      </a>
                    </>
                  )}
                  {" "}·{" "}
                  <a
                    href={best.uniprot_url ?? `https://www.uniprot.org/uniprotkb/${best.uniprot_accession}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="font-mono text-[0.7rem] text-brand-ink hover:underline"
                  >
                    {best.uniprot_accession}
                  </a>
                  {" "}· frame <span className="font-mono">{best.frame}</span> ({best.dna_start}–{best.dna_end} bp, {best.peptide_len} aa) · e-value{" "}
                  <span className="font-mono">{formatEvalue(best.evalue)}</span>
                </p>
              )}
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase ${
                best
                  ? "border-verified-border bg-verified-soft text-verified"
                  : "border-line bg-surface-muted text-ink-secondary"
              }`}
            >
              {protein.status.replace(/_/g, " ")}
            </span>
          </div>

          {!best ? (
            <p className="mt-3 text-xs text-ink-muted">{protein.note}</p>
          ) : (
            <div className="mt-4 space-y-3.5">
              {best.function_summary && (
                <div className="rounded-xl border border-line-subtle bg-surface-subtle/60 p-3.5 text-xs leading-relaxed text-ink-secondary">
                  <div className="mb-1 font-mono text-[0.62rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
                    Curated Function Summary
                  </div>
                  {best.function_summary}
                </div>
              )}

              {best.lineage.length > 0 && (
                <p className="text-[0.7rem] text-ink-muted">
                  <span className="mr-1.5 font-mono uppercase">Lineage:</span>
                  {best.lineage.slice(-6).join(" › ")}
                </p>
              )}

              {best.subcellular_locations.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="mr-1 font-mono text-[0.64rem] font-semibold uppercase text-ink-muted">
                    Location:
                  </span>
                  {best.subcellular_locations.map((loc) => (
                    <span
                      key={loc}
                      className="rounded-md border border-line bg-surface px-2 py-0.5 text-[0.7rem] text-ink-secondary"
                    >
                      {loc}
                    </span>
                  ))}
                </div>
              )}

              {best.domains.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="mr-1 font-mono text-[0.64rem] font-semibold uppercase text-ink-muted">
                    Domains:
                  </span>
                  {best.domains.map((dom) => (
                    <span
                      key={`${dom.database}-${dom.id}`}
                      className="rounded-md border border-brand-soft-border bg-brand-soft/60 px-2 py-0.5 font-mono text-[0.66rem] text-brand-ink"
                    >
                      {dom.database}: {dom.id} ({dom.name})
                    </span>
                  ))}
                </div>
              )}

              {best.go_terms.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="mr-1 font-mono text-[0.64rem] font-semibold uppercase text-ink-muted">
                    GO Terms:
                  </span>
                  {best.go_terms.map((go) => (
                    <span
                      key={go.id}
                      className="rounded-md border border-line bg-surface-subtle px-2 py-0.5 text-[0.68rem] text-ink-secondary"
                      title={`${go.aspect} (${go.id})`}
                    >
                      <span className="font-mono text-[0.6rem] text-ink-muted">{go.id}</span>{" "}
                      {go.term}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
