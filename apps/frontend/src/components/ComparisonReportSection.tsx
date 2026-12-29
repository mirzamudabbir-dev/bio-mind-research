import { useState } from "react";
import type { ComparePairwise, ComparisonData } from "../api";
import { SpeciesIdCard } from "./report/SpeciesIdCard";

function chunkAlignment(a: string, m: string, b: string, width = 60) {
  const blocks: Array<{ offset: number; a: string; m: string; b: string }> = [];
  for (let i = 0; i < a.length; i += width) {
    blocks.push({
      offset: i + 1,
      a: a.slice(i, i + width),
      m: m.slice(i, i + width),
      b: b.slice(i, i + width),
    });
  }
  return blocks;
}

function matrixCellStyle(pct: number, isDiagonal: boolean): string {
  if (isDiagonal) return "bg-surface-muted/80 text-ink-muted font-mono";
  if (pct >= 99.99) return "bg-verified-soft text-verified font-semibold";
  if (pct >= 85) return "bg-brand-soft text-brand-ink font-semibold";
  if (pct >= 60) return "bg-warning-soft text-warning font-medium";
  return "bg-danger-soft text-danger font-medium";
}

function PairwiseCard({ pair }: { pair: ComparePairwise }) {
  const [showAlignment, setShowAlignment] = useState(pair.total_differences <= 40);
  const [showDiffs, setShowDiffs] = useState(pair.total_differences > 0 && pair.total_differences <= 25);

  const blocks =
    pair.aligned_a_preview && pair.match_line_preview && pair.aligned_b_preview
      ? chunkAlignment(pair.aligned_a_preview, pair.match_line_preview, pair.aligned_b_preview)
      : [];

  return (
    <div className="break-inside-avoid rounded-xl border border-line bg-surface-subtle/50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="bm-display text-sm font-semibold text-ink">
            {pair.label_a} <span className="font-normal text-ink-muted">vs</span> {pair.label_b}
          </h4>
          <p className="mt-0.5 font-mono text-[0.68rem] uppercase tracking-[0.06em] text-ink-muted">
            {pair.alignment_method.replace(/_/g, " ")}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {pair.is_identical && (
            <span className="rounded-full border border-verified-border bg-verified-soft px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase text-verified">
              Identical
            </span>
          )}
          {pair.is_reverse_complement_identical && (
            <span className="rounded-full border border-brand-soft-border bg-brand-soft px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase text-brand-ink">
              Reverse Complement
            </span>
          )}
          <span className="bm-tabular rounded-full border border-line bg-surface px-2.5 py-0.5 font-mono text-xs font-bold text-ink">
            {pair.identity_pct.toFixed(2)}% identity
          </span>
        </div>
      </div>

      {/* Metrics grid */}
      <div className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4 lg:grid-cols-6">
        <div className="rounded-lg border border-line-subtle bg-surface px-2.5 py-2">
          <div className="font-mono text-[0.6rem] uppercase text-ink-muted">Matches</div>
          <div className="bm-tabular mt-0.5 font-mono font-semibold text-verified">{pair.matches}</div>
        </div>
        <div className="rounded-lg border border-line-subtle bg-surface px-2.5 py-2">
          <div className="font-mono text-[0.6rem] uppercase text-ink-muted">Mismatches</div>
          <div className="bm-tabular mt-0.5 font-mono font-semibold text-danger">{pair.mismatches}</div>
        </div>
        <div className="rounded-lg border border-line-subtle bg-surface px-2.5 py-2">
          <div className="font-mono text-[0.6rem] uppercase text-ink-muted">Gaps (Ins / Del)</div>
          <div className="bm-tabular mt-0.5 font-mono font-semibold text-warning">
            {pair.gaps} ({pair.insertions_in_b}/{pair.deletions_in_b})
          </div>
        </div>
        <div className="rounded-lg border border-line-subtle bg-surface px-2.5 py-2">
          <div className="font-mono text-[0.6rem] uppercase text-ink-muted">9-mer Overlap</div>
          <div className="bm-tabular mt-0.5 font-mono font-semibold text-ink">
            {pair.kmer_jaccard_pct.toFixed(1)}%
          </div>
        </div>
        <div className="rounded-lg border border-line-subtle bg-surface px-2.5 py-2">
          <div className="font-mono text-[0.6rem] uppercase text-ink-muted">Length / GC Diff</div>
          <div className="bm-tabular mt-0.5 font-mono font-semibold text-ink-secondary">
            {pair.length_diff >= 0 ? `+${pair.length_diff}` : pair.length_diff} bp ·{" "}
            {pair.gc_diff_pct >= 0 ? `+${pair.gc_diff_pct}` : pair.gc_diff_pct}%
          </div>
        </div>
        <div className="rounded-lg border border-line-subtle bg-surface px-2.5 py-2">
          <div className="font-mono text-[0.6rem] uppercase text-ink-muted">Longest Match</div>
          <div className="bm-tabular mt-0.5 font-mono font-semibold text-bio-ink">
            {pair.longest_common_run ? `${pair.longest_common_run.length} bp` : "—"}
          </div>
        </div>
      </div>

      {pair.dnabert2_cosine_similarity !== undefined && pair.dnabert2_cosine_similarity !== null && (
        <p className="mt-2.5 text-xs text-ink-secondary">
          <span className="font-mono text-[0.68rem] uppercase text-neural">DNABERT-2 cosine similarity:</span>{" "}
          <span className="bm-tabular font-mono font-semibold text-ink">
            {pair.dnabert2_cosine_similarity.toFixed(4)}
          </span>{" "}
          <span className="text-ink-muted">
            (model representation signal only — not alignment identity or evolutionary distance)
          </span>
        </p>
      )}

      {pair.note && <p className="mt-2 text-xs text-ink-muted">{pair.note}</p>}

      {/* Toggles */}
      <div className="no-print mt-3 flex flex-wrap gap-2">
        {blocks.length > 0 && (
          <button
            type="button"
            onClick={() => setShowAlignment((v) => !v)}
            className="bm-btn-secondary cursor-pointer rounded-lg px-2.5 py-1 text-xs font-medium"
          >
            {showAlignment ? "Hide" : "Show"} Alignment View
          </button>
        )}
        {pair.differences.length > 0 && (
          <button
            type="button"
            onClick={() => setShowDiffs((v) => !v)}
            className="bm-btn-secondary cursor-pointer rounded-lg px-2.5 py-1 text-xs font-medium"
          >
            {showDiffs ? "Hide" : "Show"} Differences ({pair.total_differences})
          </button>
        )}
      </div>

      {/* Aligned Sequence Diff Viewer */}
      {showAlignment && blocks.length > 0 && (
        <div className="mt-3 overflow-x-auto rounded-lg border border-line bg-surface p-3 font-mono text-[0.72rem] leading-snug">
          <p className="mb-2 text-[0.65rem] text-ink-muted">
            Key: <span className="text-verified">|</span> match ·{" "}
            <span className="text-danger">.</span> substitution · space = gap
            {pair.alignment_truncated && " (preview capped at first 600 columns)"}
          </p>
          <div className="space-y-3">
            {blocks.map((blk) => (
              <div key={blk.offset} className="whitespace-pre">
                <div className="text-ink-secondary">
                  <span className="mr-2 inline-block w-10 select-none text-right text-[0.65rem] text-ink-muted">
                    {blk.offset}
                  </span>
                  <span className="text-ink">{blk.a}</span>{" "}
                  <span className="text-[0.62rem] text-ink-muted">({pair.label_a})</span>
                </div>
                <div className="text-brand">
                  <span className="mr-2 inline-block w-10 select-none" />
                  {blk.m}
                </div>
                <div className="text-ink-secondary">
                  <span className="mr-2 inline-block w-10 select-none" />
                  <span className="text-ink">{blk.b}</span>{" "}
                  <span className="text-[0.62rem] text-ink-muted">({pair.label_b})</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Difference List Table */}
      {showDiffs && pair.differences.length > 0 && (
        <div className="mt-3 overflow-x-auto rounded-lg border border-line bg-surface">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-line bg-surface-subtle font-mono text-[0.64rem] uppercase text-ink-muted">
                <th className="py-2 pl-3 pr-2">Type</th>
                <th className="py-2 pr-3">Pos ({pair.label_a})</th>
                <th className="py-2 pr-3">Pos ({pair.label_b})</th>
                <th className="py-2 pr-3">Change</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle font-mono">
              {pair.differences.map((d, idx) => (
                <tr key={`${d.alignment_pos ?? idx}-${d.diff_type}`}>
                  <td className="py-1.5 pl-3 pr-2">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[0.62rem] font-semibold uppercase ${
                        d.diff_type === "substitution"
                          ? "bg-danger-soft text-danger"
                          : "bg-warning-soft text-warning"
                      }`}
                    >
                      {d.diff_type}
                    </span>
                  </td>
                  <td className="bm-tabular py-1.5 pr-3 text-ink-secondary">{d.pos_a ?? "—"}</td>
                  <td className="bm-tabular py-1.5 pr-3 text-ink-secondary">{d.pos_b ?? "—"}</td>
                  <td className="py-1.5 pr-3 font-semibold text-ink">
                    {d.base_a} → {d.base_b}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {pair.differences_truncated && (
            <p className="border-t border-line-subtle px-3 py-2 text-[0.68rem] text-ink-muted">
              Showing first {pair.differences.length} of {pair.total_differences} differences.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export function ComparisonReportSection({ data }: { data: ComparisonData }) {
  return (
    <section className="space-y-4">
      {/* Verdict Card */}
      <div
        className={`break-inside-avoid rounded-2xl border p-5 ${
          data.all_identical
            ? "border-verified-border bg-verified-soft"
            : data.any_reverse_complement_match && data.sequence_count === 2
              ? "border-brand-soft-border bg-brand-soft"
              : "border-line bg-surface"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
              DNA Comparison Result
            </p>
            <h3 className="bm-display mt-1 text-lg font-bold text-ink">
              {data.all_identical
                ? "All Sequences Are Identical"
                : data.any_reverse_complement_match && data.sequence_count === 2
                  ? "Exact Reverse-Complement Match"
                  : `${data.distinct_sequence_count} Unique Sequence${data.distinct_sequence_count === 1 ? "" : "s"} Found`}
            </h3>
            <p className="mt-1 text-sm text-ink-secondary">{data.summary_verdict}</p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs font-mono">
            <span className="bm-tabular rounded-lg border border-line bg-surface px-3 py-1.5 text-ink">
              {data.sequence_count} sequences
            </span>
            <span className="bm-tabular rounded-lg border border-line bg-surface px-3 py-1.5 text-ink">
              {data.length_min === data.length_max
                ? `${data.length_min} bp (equal)`
                : `${data.length_min}–${data.length_max} bp`}
            </span>
            {data.shared_kmer_jaccard_pct !== null && (
              <span className="bm-tabular rounded-lg border border-line bg-surface px-3 py-1.5 text-ink">
                Shared k-mer: {data.shared_kmer_jaccard_pct}%
              </span>
            )}
          </div>
        </div>

        {/* Identical groups */}
        {data.identical_groups.some((g) => g.length > 1) && (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-line-subtle pt-3 text-xs">
            <span className="font-mono uppercase text-ink-muted">Identical groups:</span>
            {data.identical_groups.map((grp, i) => (
              <span
                key={i}
                className="rounded-md border border-line bg-surface px-2 py-0.5 font-mono text-ink"
              >
                {grp.join(" = ")}
              </span>
            ))}
          </div>
        )}

        {/* Equal-length conservation summary */}
        {data.equal_length && data.conserved_columns_count !== null && (
          <div className="mt-3 border-t border-line-subtle pt-3 text-xs text-ink-secondary">
            <strong className="text-ink">Column conservation:</strong>{" "}
            <span className="bm-tabular font-mono">{data.conserved_columns_count}</span> conserved (
            <span className="bm-tabular font-mono">{data.conserved_positions_pct}%</span>) ·{" "}
            <span className="bm-tabular font-mono">{data.variable_columns_count}</span> variable
            position{data.variable_columns_count === 1 ? "" : "s"}
          </div>
        )}
      </div>

      {/* Per-DNA Details Table */}
      <div className="bm-card break-inside-avoid rounded-2xl p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="bm-display text-sm font-semibold tracking-tight text-ink">
            Individual DNA Details
          </h3>
          <span className="bm-tabular font-mono text-[0.68rem] text-ink-muted">
            {data.sequences.length} sequence{data.sequences.length === 1 ? "" : "s"}
          </span>
        </div>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-line bg-surface-subtle font-mono text-[0.64rem] uppercase tracking-[0.06em] text-ink-muted">
                <th className="py-2.5 pl-3 pr-3">Label</th>
                <th className="py-2.5 pr-3">Organism</th>
                <th className="py-2.5 pr-3 text-right">Length</th>
                <th className="py-2.5 pr-3 text-right">GC%</th>
                <th className="py-2.5 pr-3">Base Counts (A/C/G/T/N)</th>
                <th className="py-2.5 pr-3">SHA-256</th>
                <th className="py-2.5 pr-3">Blood Group</th>
                <th className="py-2.5 pr-3">NCBI BLASTn Match</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle text-ink-secondary">
              {data.sequences.map((seq) => {
                const bc = seq.base_counts || {};
                const blast = seq.blast_result;
                const top = blast?.top_confident_hit;
                return (
                  <tr key={seq.index} className="hover:bg-surface-subtle/60">
                    <td className="py-2.5 pl-3 pr-3 font-semibold text-ink">{seq.label}</td>
                    <td className="py-2.5 pr-3 italic">{seq.organism ?? "—"}</td>
                    <td className="bm-tabular py-2.5 pr-3 text-right font-mono">{seq.length} bp</td>
                    <td className="bm-tabular py-2.5 pr-3 text-right font-mono">{seq.gc_content_pct}%</td>
                    <td className="bm-tabular py-2.5 pr-3 font-mono text-[0.68rem]">
                      {bc.A ?? 0}/{bc.C ?? 0}/{bc.G ?? 0}/{bc.T ?? 0}/{bc.N ?? 0}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-[0.68rem] text-ink-muted">
                      {seq.checksum_sha256.slice(0, 12)}
                    </td>
                    <td className="max-w-[14rem] py-2.5 pr-3 text-[0.7rem]">
                      {seq.blood_group_detection ? (
                        <div>
                          <div className="font-medium text-ink">
                            {seq.blood_group_detection.abo_call}
                          </div>
                          <div className="font-mono text-[0.62rem] text-ink-muted">
                            {seq.blood_group_detection.matched_rsids.length > 0
                              ? seq.blood_group_detection.matched_rsids.join(", ")
                              : seq.blood_group_detection.status.replace(/_/g, " ")}
                          </div>
                        </div>
                      ) : (
                        <span className="text-ink-muted">—</span>
                      )}
                    </td>
                    <td className="max-w-[18rem] py-2.5 pr-3">
                      {seq.species_identification && seq.species_identification.detected_name ? (
                        <div>
                          <div className="font-semibold italic text-ink">
                            {seq.species_identification.detected_name}
                          </div>
                          <div className="font-mono text-[0.64rem] text-ink-muted">
                            {seq.species_identification.status.replace(/_/g, " ")} ·{" "}
                            {seq.species_identification.concordance.agreement_count}/
                            {seq.species_identification.concordance.method_count} agree
                          </div>
                        </div>
                      ) : blast?.status === "matched" && top ? (
                        <div>
                          <div className="font-mono text-[0.68rem] font-semibold text-verified">
                            {top.accession} ({top.identity_pct}% id · {top.coverage_pct}% cov)
                          </div>
                          <div className="truncate text-[0.68rem] text-ink-muted" title={top.title}>
                            {top.title}
                          </div>
                        </div>
                      ) : blast ? (
                        <span className="font-mono text-[0.68rem] text-warning">{blast.status}</span>
                      ) : (
                        <span className="text-ink-muted">Not run</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Pairwise Identity Matrix */}
      {data.similarity_matrix.length >= 2 && (
        <div className="bm-card break-inside-avoid rounded-2xl p-5">
          <h3 className="bm-display text-sm font-semibold tracking-tight text-ink">
            Pairwise Identity Matrix (%)
          </h3>
          <div className="mt-3 overflow-x-auto">
            <table className="border-collapse text-center text-xs">
              <thead>
                <tr>
                  <th className="p-2 text-left font-mono text-[0.65rem] text-ink-muted">Seq</th>
                  {data.sequences.map((s) => (
                    <th key={s.index} className="max-w-28 truncate px-3 py-2 font-mono text-[0.68rem] text-ink">
                      {s.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.similarity_matrix.map((row, i) => (
                  <tr key={i}>
                    <td className="max-w-36 truncate pr-3 text-left font-mono text-[0.72rem] font-semibold text-ink">
                      {data.sequences[i]?.label}
                    </td>
                    {row.map((val, j) => (
                      <td
                        key={j}
                        className={`bm-tabular border border-line-subtle px-3 py-2 font-mono text-xs ${matrixCellStyle(val, i === j)}`}
                      >
                        {val.toFixed(1)}%
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Pairwise Details */}
      <div className="bm-card rounded-2xl p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="bm-display text-sm font-semibold tracking-tight text-ink">
            Pairwise Similarities &amp; Differences
          </h3>
          <span className="bm-tabular font-mono text-[0.68rem] text-ink-muted">
            {data.pairwise.length} pair{data.pairwise.length === 1 ? "" : "s"}
          </span>
        </div>
        <div className="mt-3 space-y-3">
          {data.pairwise.map((pair) => (
            <PairwiseCard key={`${pair.index_a}-${pair.index_b}`} pair={pair} />
          ))}
        </div>
      </div>

      {/* Per-sequence Species Identification cards (deduplicated by sequence checksum) */}
      {(() => {
        const seen = new Set<string>();
        const uniqueWithSpecies = data.sequences.filter((seq) => {
          if (!seq.species_identification) return false;
          if (seen.has(seq.checksum_sha256)) return false;
          seen.add(seq.checksum_sha256);
          return true;
        });
        if (uniqueWithSpecies.length === 0) return null;
        return (
          <div className="space-y-3">
            {uniqueWithSpecies.map((seq) => (
              <SpeciesIdCard
                key={seq.checksum_sha256}
                data={seq.species_identification!}
                heading={`Species ID · ${seq.label}`}
                compact
              />
            ))}
          </div>
        );
      })()}
    </section>
  );
}
