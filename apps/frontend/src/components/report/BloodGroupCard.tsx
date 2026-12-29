import type { BloodGroupDetection } from "../../api";

const STATUS_META: Record<
  BloodGroupDetection["status"],
  { label: string; card: string; badge: string }
> = {
  marker_detected: {
    label: "Marker Detected",
    card: "border-verified-border bg-verified-soft/35",
    badge: "border-verified-border bg-verified-soft text-verified",
  },
  locus_matched: {
    label: "Locus Matched",
    card: "border-brand-soft-border bg-brand-soft/35",
    badge: "border-brand-soft-border bg-brand-soft text-brand-ink",
  },
  gene_context_only: {
    label: "ISBT Gene Context",
    card: "border-warning-border bg-warning-soft/35",
    badge: "border-warning-border bg-warning-soft text-warning",
  },
  not_detected: {
    label: "Not Determinable",
    card: "border-line bg-surface",
    badge: "border-line bg-surface-muted text-ink-secondary",
  },
};

const CONF_BADGE: Record<BloodGroupDetection["confidence_level"], string> = {
  moderate: "border-brand-soft-border bg-brand-soft text-brand-ink",
  low: "border-warning-border bg-warning-soft text-warning",
  insufficient_evidence: "border-line bg-surface-muted text-ink-muted",
};

export function BloodGroupCard({ data }: { data?: BloodGroupDetection | null }) {
  if (!data) {
    return (
      <section
        id="sec-blood-group"
        className="scroll-mt-24 break-inside-avoid rounded-2xl border border-line bg-surface p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
              Common Detail · Blood Group Detection (ABO / RhD)
            </p>
            <h3 className="bm-display mt-0.5 text-base font-bold tracking-tight text-ink">
              Blood Group Status
            </h3>
          </div>
          <span className="rounded-full border border-line bg-surface-muted px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase text-ink-muted">
            Legacy Report
          </span>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-ink-muted">
          This archived report was generated before blood group marker detection was enabled.
          Re-run this analysis to evaluate canonical ABO (chr9q34.2) and RHD (chr1p36.11) loci.
        </p>
      </section>
    );
  }

  const meta = STATUS_META[data.status] ?? STATUS_META.not_detected;

  return (
    <section
      id="sec-blood-group"
      className={`scroll-mt-24 break-inside-avoid rounded-2xl border p-5 ${meta.card}`}
    >
      {/* Header row */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
            Common Detail · Blood Group Detection · {data.input_type.toUpperCase()} Mode
          </p>
          <h3 className="bm-display text-lg font-bold tracking-tight text-ink">
            ABO &amp; RhD Marker Analysis
          </h3>
          <p className="max-w-[78ch] text-xs leading-relaxed text-ink-secondary">{data.summary}</p>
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
            {data.confidence_level.replace(/_/g, " ")}
          </span>
        </div>
      </div>

      {/* ABO & RhD summary boxes */}
      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <div className="rounded-xl border border-line bg-surface px-4 py-3">
          <p className="font-mono text-[0.62rem] font-semibold uppercase tracking-[0.1em] text-ink-muted">
            ABO System (chr9q34.2)
          </p>
          <p className="mt-1 text-sm font-semibold text-ink">{data.abo_call}</p>
        </div>
        <div className="rounded-xl border border-line bg-surface px-4 py-3">
          <p className="font-mono text-[0.62rem] font-semibold uppercase tracking-[0.1em] text-ink-muted">
            RhD System (chr1p36.11)
          </p>
          <p className="mt-1 text-sm font-semibold text-ink">{data.rhd_call}</p>
        </div>
        <div className="rounded-xl border border-line bg-surface px-4 py-3 sm:col-span-2 lg:col-span-1">
          <p className="font-mono text-[0.62rem] font-semibold uppercase tracking-[0.1em] text-ink-muted">
            Panel Screened
          </p>
          <p className="bm-tabular mt-1 font-mono text-sm font-semibold text-ink">
            {data.matched_markers.length} matched / {data.markers_checked_count} checked
          </p>
          <p className="mt-0.5 truncate font-mono text-[0.64rem] text-ink-muted" title={data.markers_checked.join(", ")}>
            {data.markers_checked.join(", ")}
          </p>
        </div>
      </div>

      {/* Combined mode REF -> ALT blood group comparison */}
      {data.ref_vs_alt_comparison && (
        <div
          className={`mt-3 rounded-xl border px-4 py-3 text-xs ${
            data.ref_vs_alt_comparison.changes_blood_group_signal
              ? "border-warning-border bg-warning-soft/60 text-ink"
              : "border-line bg-surface text-ink-secondary"
          }`}
        >
          <p className="font-mono text-[0.64rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
            Combined REF → ALT Comparison
          </p>
          <p className="mt-1">
            <strong>REF sequence:</strong> {data.ref_vs_alt_comparison.ref_abo_signal} →{" "}
            <strong>ALT sequence:</strong> {data.ref_vs_alt_comparison.alt_abo_signal}
          </p>
          {data.ref_vs_alt_comparison.changed_markers.length > 0 && (
            <p className="mt-1 font-mono text-[0.68rem]">
              Changed marker(s):{" "}
              {data.ref_vs_alt_comparison.changed_markers
                .map((c) => `${c.rsid} (${c.ref_tag ?? "none"} → ${c.alt_tag ?? "none"})`)
                .join(", ")}
            </p>
          )}
        </div>
      )}

      {/* ISBT Blood Group Gene Context */}
      {data.isbt_genes_detected.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-line-subtle bg-surface/80 px-3.5 py-2.5 text-xs">
          <span className="font-mono text-[0.64rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
            ISBT Blood Group Gene(s):
          </span>
          {data.isbt_genes_detected.map((g) => (
            <span
              key={g.gene}
              className="rounded-md border border-brand-soft-border bg-brand-soft px-2 py-0.5 text-[0.7rem] text-brand-ink"
              title={`${g.description} (via ${g.source})`}
            >
              <strong className="font-mono">{g.gene}</strong> · {g.system} ({g.source})
            </span>
          ))}
        </div>
      )}

      {/* Compare mode per-sequence table */}
      {data.sequence_results.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-line bg-surface">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-line bg-surface-subtle font-mono text-[0.63rem] uppercase tracking-[0.06em] text-ink-muted">
                <th className="py-2.5 pl-3 pr-3">Sequence</th>
                <th className="py-2.5 pr-3">Status</th>
                <th className="py-2.5 pr-3">ABO Signal</th>
                <th className="py-2.5 pr-3">RhD Signal</th>
                <th className="py-2.5 pr-3">Matched Markers</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle text-ink-secondary">
              {data.sequence_results.map((sr) => (
                <tr key={sr.index} className="hover:bg-surface-subtle/60">
                  <td className="py-2.5 pl-3 pr-3 font-semibold text-ink">{sr.label}</td>
                  <td className="py-2.5 pr-3 font-mono text-[0.66rem] uppercase">
                    {sr.status.replace(/_/g, " ")}
                  </td>
                  <td className="py-2.5 pr-3 text-ink">{sr.abo_call}</td>
                  <td className="py-2.5 pr-3">{sr.rhd_call}</td>
                  <td className="py-2.5 pr-3 font-mono text-[0.68rem]">
                    {sr.matched_rsids.length > 0 ? sr.matched_rsids.join(", ") : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Matched canonical marker details table */}
      {data.matched_markers.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-line bg-surface">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-line bg-surface-subtle font-mono text-[0.63rem] uppercase tracking-[0.06em] text-ink-muted">
                <th className="py-2.5 pl-3 pr-3">Marker</th>
                <th className="py-2.5 pr-3">Gene / Region</th>
                <th className="py-2.5 pr-3">Match Source</th>
                <th className="py-2.5 pr-3">Observed Allele</th>
                <th className="py-2.5 pr-3">Interpretation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-subtle text-ink-secondary">
              {data.matched_markers.map((m, idx) => (
                <tr key={`${m.rsid}-${m.source_mode}-${m.sequence_label ?? idx}`}>
                  <td className="py-2.5 pl-3 pr-3 font-mono font-semibold">
                    {m.source_url ? (
                      <a
                        href={m.source_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-brand-ink hover:underline"
                      >
                        {m.rsid}
                      </a>
                    ) : (
                      <span className="text-ink">{m.rsid}</span>
                    )}
                    {m.sequence_label && (
                      <div className="font-sans text-[0.64rem] font-normal text-ink-muted">
                        {m.sequence_label}
                      </div>
                    )}
                  </td>
                  <td className="py-2.5 pr-3">
                    <span className="font-mono font-semibold text-ink">{m.gene}</span>{" "}
                    <span className="text-ink-muted">· {m.exon}</span>
                    <div className="font-mono text-[0.64rem] text-ink-muted">{m.cdna_label}</div>
                  </td>
                  <td className="py-2.5 pr-3 font-mono text-[0.66rem]">
                    {m.matched_via}
                    {m.position_in_sequence && (
                      <div className="text-ink-muted">bp {m.position_in_sequence}</div>
                    )}
                  </td>
                  <td className="py-2.5 pr-3 font-mono text-[0.7rem] text-ink">
                    {m.observed_plus_allele ? (
                      <>
                        +{m.observed_plus_allele}
                        {m.observed_transcript_allele && (
                          <span className="text-ink-muted"> (tx {m.observed_transcript_allele})</span>
                        )}
                      </>
                    ) : (
                      <span className="text-ink-muted">—</span>
                    )}
                  </td>
                  <td className="max-w-[26rem] py-2.5 pr-3 text-[0.72rem] leading-relaxed">
                    {m.interpretation}
                    {m.is_proxy_only && (
                      <span className="ml-1.5 rounded bg-warning-soft px-1.5 py-0.5 font-mono text-[0.6rem] font-semibold uppercase text-warning">
                        Proxy only
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Honest scientific limitations */}
      <div className="mt-3 space-y-1 text-[0.7rem] leading-relaxed text-ink-muted">
        <p>
          <strong className="text-ink-secondary">Method:</strong> {data.method}.
        </p>
        {data.limitations.length > 0 && (
          <ul className="list-disc space-y-0.5 pl-4">
            {data.limitations.map((lim, i) => (
              <li key={i}>{lim}</li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
