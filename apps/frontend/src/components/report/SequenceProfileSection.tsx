import type { SequenceProfile } from "../../api";

interface SequenceProfileSectionProps {
  profile: SequenceProfile;
}

const BASE_COLORS: Record<string, string> = {
  A: "var(--bm-nt-a)",
  C: "var(--bm-nt-c)",
  G: "var(--bm-nt-g)",
  T: "var(--bm-nt-t)",
  N: "var(--bm-ink-muted)",
};

const MOTIF_CATEGORY_BADGE: Record<string, string> = {
  core_promoter: "border-bio-border bg-bio-soft text-bio-ink",
  enhancer_tf: "border-brand-soft-border bg-brand-soft text-brand-ink",
  translation: "border-warning-border bg-warning-soft text-warning",
  polyadenylation: "border-neural-border bg-neural-soft text-ink",
  codon: "border-line bg-surface-muted text-ink-muted",
};

function GcProfileChart({ bins }: { bins: SequenceProfile["gc_profile"] }) {
  if (bins.length < 2) return null;
  const w = 640;
  const h = 150;
  const padX = 28;
  const padY = 16;
  const innerW = w - padX * 2;
  const innerH = h - padY * 2;

  const pts = bins.map((b, i) => {
    const x = padX + (i / (bins.length - 1)) * innerW;
    const y = padY + (1 - Math.max(0, Math.min(100, b.gc_pct)) / 100) * innerH;
    return { x, y, b };
  });

  const linePath = pts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
  const areaPath = `${linePath} L ${pts[pts.length - 1].x.toFixed(1)} ${(padY + innerH).toFixed(1)} L ${pts[0].x.toFixed(1)} ${(padY + innerH).toFixed(1)} Z`;
  const midY = padY + 0.5 * innerH;
  const maxGc = Math.max(...bins.map((b) => b.gc_pct));
  const minGc = Math.min(...bins.map((b) => b.gc_pct));

  return (
    <div className="bm-card break-inside-avoid rounded-2xl p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 className="bm-display text-sm font-semibold text-ink">Sliding-Window GC% Profile</h4>
        <span className="bm-tabular font-mono text-[0.68rem] text-ink-muted">
          Range {minGc.toFixed(1)}% – {maxGc.toFixed(1)}% · {bins.length} bins
        </span>
      </div>
      <div className="mt-3 overflow-hidden rounded-xl border border-line-subtle bg-surface-subtle/40 p-2">
        <svg
          viewBox={`0 0 ${w} ${h}`}
          className="h-36 w-full"
          role="img"
          aria-label="GC percentage across sequence positions"
        >
          {/* 50% reference line */}
          <line
            x1={padX}
            x2={w - padX}
            y1={midY}
            y2={midY}
            stroke="var(--bm-line-input)"
            strokeDasharray="4 4"
            strokeWidth="1"
          />
          <text x="4" y={midY + 3} fontSize="9" fill="var(--bm-ink-muted)" fontFamily="var(--font-mono)">
            50%
          </text>
          <text x="4" y={padY + 6} fontSize="9" fill="var(--bm-ink-muted)" fontFamily="var(--font-mono)">
            100
          </text>
          <text x="10" y={padY + innerH} fontSize="9" fill="var(--bm-ink-muted)" fontFamily="var(--font-mono)">
            0
          </text>
          <path d={areaPath} fill="var(--bm-bio-soft)" />
          <path d={linePath} fill="none" stroke="var(--bm-bio)" strokeWidth="2.2" strokeLinejoin="round" />
          {pts.map((p) => (
            <circle key={p.b.bin_index} cx={p.x} cy={p.y} r="3" fill="var(--bm-bio)">
              <title>
                {`pos ${p.b.start_pos}–${p.b.end_pos}: GC ${p.b.gc_pct}% (${p.b.cpg_count} CpG)`}
              </title>
            </circle>
          ))}
        </svg>
      </div>
      <p className="mt-2 text-[0.7rem] text-ink-muted">
        Hover any point to inspect exact nucleotide span and CpG count. Peaks above 50% often correlate with GC-rich promoter or coding exons.
      </p>
    </div>
  );
}

export function SequenceProfileSection({ profile }: SequenceProfileSectionProps) {
  const bases = (["A", "C", "G", "T", "N"] as const).filter(
    (b) => b !== "N" || (profile.base_counts.N ?? 0) > 0,
  );
  const entropyPct = Math.min(100, (profile.shannon_entropy_bits / 2.0) * 100);
  const regHits = profile.regulatory_motifs?.hits ?? [];
  const motifSummary = profile.regulatory_motifs?.summary ?? [];

  return (
    <section id="sec-sequence" className="scroll-mt-24 space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
            Deterministic Molecular Properties
          </p>
          <h3 className="bm-display mt-0.5 text-lg font-bold tracking-tight text-ink">
            DNA Sequence Intelligence
          </h3>
        </div>
        {(profile.cpg_island_like || profile.cpg_enriched_short) && (
          <span className="rounded-full border border-bio-border bg-bio-soft px-3 py-1 font-mono text-[0.66rem] font-semibold text-bio-ink">
            {profile.cpg_island_like ? "CpG-island-like" : "CpG-enriched (short)"}
          </span>
        )}
      </div>

      {/* Composition & Thermodynamics Card */}
      <div className="bm-card break-inside-avoid rounded-2xl p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h4 className="bm-display text-sm font-semibold text-ink">
            Nucleotide Composition &amp; Physical Properties
          </h4>
          <span className="bm-tabular font-mono text-xs text-ink-muted">
            {profile.length_bp.toLocaleString()} bp
          </span>
        </div>

        {/* Stacked Base Bar */}
        <div className="mt-3 flex h-3.5 w-full overflow-hidden rounded-full border border-line-subtle">
          {bases.map((b) => {
            const pct = profile.base_pct[b] ?? 0;
            if (pct <= 0) return null;
            return (
              <div
                key={b}
                title={`${b}: ${profile.base_counts[b] ?? 0} (${pct.toFixed(1)}%)`}
                style={{ width: `${pct}%`, backgroundColor: BASE_COLORS[b] }}
              />
            );
          })}
        </div>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 font-mono text-xs text-ink-secondary">
          {bases.map((b) => (
            <span key={b} className="inline-flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="size-2.5 rounded-sm"
                style={{ backgroundColor: BASE_COLORS[b] }}
              />
              <strong className="text-ink">{b}</strong>
              <span className="bm-tabular">
                {(profile.base_counts[b] ?? 0).toLocaleString()} ({(profile.base_pct[b] ?? 0).toFixed(1)}%)
              </span>
            </span>
          ))}
        </div>

        {/* Metric Tiles */}
        <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
          {[
            { label: "GC Content", val: `${profile.gc_content_pct.toFixed(1)}%`, sub: `AT ${profile.at_content_pct.toFixed(1)}%` },
            { label: "GC / AT Skew", val: `${profile.gc_skew >= 0 ? "+" : ""}${profile.gc_skew.toFixed(2)}`, sub: `AT ${profile.at_skew >= 0 ? "+" : ""}${profile.at_skew.toFixed(2)}` },
            { label: "Est. Tm", val: profile.estimated_tm_c !== null ? `${profile.estimated_tm_c.toFixed(1)} °C` : "—", sub: "Fragment est." },
            { label: "CpG O/E", val: profile.cpg_obs_exp_ratio.toFixed(2), sub: `${profile.cpg_count} CpG sites` },
            { label: "Entropy", val: `${profile.shannon_entropy_bits.toFixed(2)} bits`, sub: profile.complexity_tier },
            { label: "6-mer Diversity", val: profile.kmer_diversity_6mer !== null ? `${(profile.kmer_diversity_6mer * 100).toFixed(0)}%` : "—", sub: profile.kmer_diversity_3mer !== null ? `3-mer ${(profile.kmer_diversity_3mer * 100).toFixed(0)}%` : "Short seq" },
          ].map((m) => (
            <div key={m.label} className="rounded-xl border border-line-subtle bg-surface-subtle/60 px-3 py-2.5">
              <p className="font-mono text-[0.6rem] uppercase tracking-[0.08em] text-ink-muted">{m.label}</p>
              <p className="bm-tabular mt-0.5 font-mono text-sm font-bold text-ink">{m.val}</p>
              <p className="mt-0.5 truncate text-[0.66rem] text-ink-muted">{m.sub}</p>
            </div>
          ))}
        </div>

        {/* Entropy Complexity Bar */}
        <div className="mt-3 rounded-xl border border-line-subtle bg-surface-subtle/40 px-3 py-2">
          <div className="flex items-center justify-between text-[0.7rem]">
            <span className="font-medium text-ink">Sequence Complexity ({profile.complexity_tier})</span>
            <span className="bm-tabular font-mono text-ink-muted">
              {profile.shannon_entropy_bits.toFixed(2)} / 2.00 bits max
            </span>
          </div>
          <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-surface-muted">
            <div className="h-full rounded-full bg-brand" style={{ width: `${entropyPct}%` }} />
          </div>
        </div>
      </div>

      {/* Sliding GC% chart */}
      <GcProfileChart bins={profile.gc_profile} />

      {/* Motifs + ORFs Grid */}
      <div className="grid gap-4 lg:grid-cols-2">
        {/* Canonical Regulatory Motifs Card */}
        <div className="bm-card break-inside-avoid rounded-2xl p-5">
          <div className="flex items-baseline justify-between gap-2">
            <h4 className="bm-display text-sm font-semibold text-ink">Canonical Motif Scan</h4>
            <span className="bm-tabular font-mono text-[0.66rem] text-ink-muted">
              {profile.regulatory_motifs.regulatory_hit_count} regulatory hit
              {profile.regulatory_motifs.regulatory_hit_count === 1 ? "" : "s"}
            </span>
          </div>

          {motifSummary.length === 0 ? (
            <p className="mt-3 text-xs text-ink-muted">
              No canonical IUPAC promoter, enhancer, or poly-A motifs detected in this span.
            </p>
          ) : (
            <>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {motifSummary.map((m) => (
                  <span
                    key={m.motif}
                    title={m.description}
                    className={`rounded-full border px-2.5 py-0.5 font-mono text-[0.65rem] ${
                      MOTIF_CATEGORY_BADGE[m.category] ?? MOTIF_CATEGORY_BADGE.codon
                    }`}
                  >
                    {m.motif} ×{m.count}
                  </span>
                ))}
              </div>
              {regHits.length > 0 && (
                <div className="mt-3 max-h-48 overflow-y-auto rounded-xl border border-line-subtle">
                  <table className="w-full border-collapse text-left font-mono text-[0.68rem]">
                    <thead className="sticky top-0 bg-surface-subtle text-[0.6rem] uppercase text-ink-muted">
                      <tr>
                        <th className="px-2.5 py-1.5">Motif</th>
                        <th className="px-2.5 py-1.5">Pos (1-based)</th>
                        <th className="px-2.5 py-1.5">Str</th>
                        <th className="px-2.5 py-1.5">Match</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line-subtle text-ink-secondary">
                      {regHits.map((h, i) => (
                        <tr key={`${h.motif}-${h.start_pos}-${i}`}>
                          <td className="px-2.5 py-1 text-ink">{h.motif}</td>
                          <td className="bm-tabular px-2.5 py-1">
                            {h.start_pos}–{h.end_pos}
                          </td>
                          <td className="px-2.5 py-1">{h.strand}</td>
                          <td className="px-2.5 py-1 text-bio-ink">{h.matched_seq}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
          <p className="mt-2.5 text-[0.68rem] text-ink-muted">{profile.regulatory_motifs.note}</p>
        </div>

        {/* 6-Frame ORF Scan Card */}
        <div className="bm-card break-inside-avoid rounded-2xl p-5">
          <div className="flex items-baseline justify-between gap-2">
            <h4 className="bm-display text-sm font-semibold text-ink">6-Frame ORF Scan</h4>
            <span className="bm-tabular font-mono text-[0.66rem] text-ink-muted">
              {profile.orfs.length} complete ATG→Stop ORF{profile.orfs.length === 1 ? "" : "s"}
            </span>
          </div>

          {profile.orfs.length === 0 ? (
            <p className="mt-3 text-xs text-ink-muted">
              No complete ATG-to-Stop open reading frames found in this sequence window (partial ORFs may extend past either edge).
            </p>
          ) : (
            <div className="mt-3 space-y-2">
              {profile.orfs.map((o, idx) => (
                <div
                  key={`${o.frame}-${o.start_pos}-${idx}`}
                  className="rounded-xl border border-line-subtle bg-surface-subtle/50 p-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[0.7rem]">
                    <span className="rounded bg-surface-muted px-2 py-0.5 font-semibold text-ink">
                      Frame {o.frame}
                    </span>
                    <span className="bm-tabular text-ink-secondary">
                      {o.start_pos}–{o.end_pos} · {o.length_bp} bp ({o.length_aa} aa)
                    </span>
                  </div>
                  <p className="mt-1.5 break-all font-mono text-[0.68rem] text-bio-ink">
                    {o.protein_preview}
                  </p>
                </div>
              ))}
            </div>
          )}

          {profile.homopolymer_runs.length > 0 && (
            <div className="mt-3 border-t border-line-subtle pt-3">
              <p className="font-mono text-[0.62rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
                Homopolymer Runs (≥5 bp)
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1.5 font-mono text-[0.65rem]">
                {profile.homopolymer_runs.map((r, i) => (
                  <span
                    key={`${r.base}-${r.start_pos}-${i}`}
                    className="rounded border border-warning-border bg-warning-soft px-2 py-0.5 text-warning"
                  >
                    {r.base}×{r.length} @{r.start_pos}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
