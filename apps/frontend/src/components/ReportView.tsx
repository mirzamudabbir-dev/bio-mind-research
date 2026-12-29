import { useState } from "react";
import {
  fetchReportDownloadUrl,
  type CitationItem,
  type ReportEnvelope,
  type VerificationCheckItem,
} from "../api";
import { ComparisonReportSection } from "./ComparisonReportSection";
import { BloodGroupCard } from "./report/BloodGroupCard";
import { DatabaseEvidenceSection } from "./report/DatabaseEvidenceSection";
import { ModelInsightsSection } from "./report/ModelInsightsSection";
import { ProteinFunctionCard } from "./report/ProteinFunctionCard";
import { SequenceProfileSection } from "./report/SequenceProfileSection";
import { SpeciesIdCard } from "./report/SpeciesIdCard";
import {
  buildReportBibtex,
  buildReportCsv,
  buildReportJson,
  buildReportMarkdown,
  buildReportTsv,
  downloadTextFile,
  printReportAsPdf,
  reportFileBase,
} from "../utils/exportReport";

interface ReportViewProps {
  envelope: ReportEnvelope;
}

function SectionList({
  title,
  tag,
  accentClass,
  items,
  emptyText,
}: {
  title: string;
  tag: string;
  accentClass: string;
  items: string[];
  emptyText: string;
}) {
  return (
    <section className="bm-card break-inside-avoid rounded-2xl p-5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span aria-hidden="true" className={`size-2 rounded-full ${accentClass}`} />
          <h3 className="bm-display text-sm font-semibold tracking-tight text-ink">{title}</h3>
        </div>
        <span className="bm-tabular rounded-md bg-surface-muted px-2 py-0.5 font-mono text-[0.65rem] text-ink-muted">
          {items.length} · {tag}
        </span>
      </div>
      {items.length === 0 ? (
        <p className="mt-3 text-sm text-ink-muted">{emptyText}</p>
      ) : (
        <ul className="mt-3.5 list-disc space-y-2.5 pl-5 text-sm leading-relaxed text-ink-secondary marker:text-brand">
          {items.map((item, idx) => (
            <li key={`${idx}-${item.slice(0, 24)}`} className="max-w-[76ch]">
              {item}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function parseLiteratureCard(line: string, citations: CitationItem[]) {
  const match = line.match(/^\[(\d+)\]\s+\(([^)]+)\)\s*([\s\S]*)$/);
  const idx = match ? Number(match[1]) : null;
  const sourceLabel = match ? match[2] : "Corpus passage";
  const excerpt = match ? match[3] : line;
  const cit = idx !== null ? citations.find((c) => c.index === idx) : undefined;
  return { idx, sourceLabel, excerpt, cit };
}

function CheckBadge({ check }: { check: VerificationCheckItem }) {
  const tone = check.passed
    ? "border-verified-border bg-verified-soft/60 text-verified"
    : check.severity === "error"
      ? "border-danger-border bg-danger-soft/70 text-danger"
      : "border-warning-border bg-warning-soft/70 text-warning";
  const icon = check.passed ? "✓" : check.severity === "error" ? "✕" : "⚠";
  return (
    <div className={`rounded-xl border px-3.5 py-2.5 ${tone}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-[0.7rem] font-semibold">
          {icon} {check.check_name.replace(/_/g, " ")}
        </span>
        <span className="font-mono text-[0.6rem] uppercase opacity-80">{check.severity}</span>
      </div>
      <p className="mt-1 text-xs leading-relaxed text-ink-secondary">{check.message}</p>
    </div>
  );
}

export function ReportView({ envelope }: ReportViewProps) {
  const { report } = envelope;
  const [exportNotice, setExportNotice] = useState("");
  const [copied, setCopied] = useState(false);
  const baseName = reportFileBase(envelope);

  const handleCopyId = async () => {
    try {
      await navigator.clipboard.writeText(report.research_id);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore
    }
  };

  const handleExport = (format: "pdf" | "csv" | "tsv" | "md" | "bib" | "json") => {
    if (format === "pdf") {
      setExportNotice("Opening print dialog — choose 'Save as PDF'.");
      printReportAsPdf(report.research_id);
      return;
    }
    if (format === "csv") {
      downloadTextFile(`${baseName}.csv`, buildReportCsv(envelope), "text/csv;charset=utf-8");
      setExportNotice(`Downloaded ${baseName}.csv (Excel-ready).`);
      return;
    }
    if (format === "tsv") {
      downloadTextFile(
        `${baseName}.tsv`,
        buildReportTsv(envelope),
        "text/tab-separated-values;charset=utf-8",
      );
      setExportNotice(`Downloaded ${baseName}.tsv.`);
      return;
    }
    if (format === "md") {
      downloadTextFile(
        `${baseName}.md`,
        buildReportMarkdown(envelope),
        "text/markdown;charset=utf-8",
      );
      setExportNotice(`Downloaded ${baseName}.md.`);
      return;
    }
    if (format === "bib") {
      downloadTextFile(
        `${baseName}.bib`,
        buildReportBibtex(envelope),
        "application/x-bibtex;charset=utf-8",
      );
      setExportNotice(`Downloaded ${baseName}.bib.`);
      return;
    }
    downloadTextFile(
      `${baseName}.json`,
      buildReportJson(envelope),
      "application/json;charset=utf-8",
    );
    setExportNotice(`Downloaded ${baseName}.json.`);
  };

  const handleArchiveDownload = async () => {
    try {
      setExportNotice("Getting R2 archive link…");
      const data = await fetchReportDownloadUrl(report.research_id);
      window.open(data.download_url, "_blank", "noopener,noreferrer");
      setExportNotice("Opened signed R2 archive link (valid 5 min).");
    } catch (err) {
      setExportNotice(err instanceof Error ? err.message : "Could not open R2 archive.");
    }
  };

  const exportButtonClass =
    "bm-btn-secondary cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium disabled:cursor-not-allowed disabled:opacity-50";

  const maxRrf = Math.max(0.0001, ...report.citations.map((c) => c.rrf_score ?? 0));
  const exec = report.executive_metrics ?? null;
  const seqProf = report.sequence_profile ?? null;
  const checks = report.verification_checks ?? [];
  const nextSteps = report.next_steps ?? [];
  const variants = report.variant_details ?? [];

  const hasModels =
    Boolean(report.model_insights?.dnabert2 || report.model_insights?.nucleotide_transformer) ||
    report.computed_results.some((c) => /DNABERT-2|Nucleotide Transformer/i.test(c));
  const hasDbCards = Boolean(report.blast_details) || variants.some((v) => v.status === "annotated");

  // Compute KPI tiles cleanly for both new and legacy saved reports
  const kpis: Array<{ label: string; value: string; sub: string }> = [];
  if (seqProf || exec?.sequence_length_bp) {
    const bp = seqProf?.length_bp ?? exec?.sequence_length_bp ?? 0;
    kpis.push({ label: "Sequence", value: `${bp.toLocaleString()} bp`, sub: report.input_type });
  } else if (exec?.genome_assembly) {
    kpis.push({ label: "Assembly", value: exec.genome_assembly, sub: report.input_type });
  }
  if (seqProf || exec?.gc_content_pct !== undefined && exec?.gc_content_pct !== null) {
    const gc = seqProf?.gc_content_pct ?? exec?.gc_content_pct ?? 0;
    const oe = seqProf?.cpg_obs_exp_ratio ?? exec?.cpg_obs_exp_ratio;
    kpis.push({
      label: "GC Content",
      value: `${gc.toFixed(1)}%`,
      sub: oe !== null && oe !== undefined ? `CpG O/E ${oe.toFixed(2)}` : "Base composition",
    });
  }
  kpis.push({
    label: "AI Models",
    value: exec ? `${exec.active_model_count ?? 0}` : hasModels ? "Active" : "—",
    sub: exec?.active_models?.length ? exec.active_models.join(", ") : "DNA + RAG",
  });
  kpis.push({
    label: "Database Facts",
    value: `${exec?.database_hit_count ?? report.database_annotated_facts.length}`,
    sub: `${report.database_annotated_facts.length} verified line(s)`,
  });
  kpis.push({
    label: "Citations",
    value: `${report.citations.length}`,
    sub: `${report.literature_supported_findings.length} snippet(s)`,
  });
  kpis.push({
    label: "Checks",
    value: checks.length > 0
      ? `${checks.filter((c) => c.passed).length}/${checks.length}`
      : report.verification_passed
        ? "Passed"
        : "Flagged",
    sub: report.verification_passed ? "No blocking errors" : "Review warnings",
  });

  const jumpLinks = [
    { id: "sec-summary", label: "Summary", show: true },
    { id: "sec-blood-group", label: "Blood Group", show: true },
    { id: "sec-species", label: "Species ID", show: Boolean(report.species_identification) },
    { id: "sec-protein", label: "Protein & Panel", show: Boolean(report.protein_analysis || report.species_panel_result) },
    { id: "sec-models", label: "AI Models", show: hasModels },
    { id: "sec-sequence", label: "DNA Profile", show: Boolean(seqProf) },
    { id: "sec-databases", label: "Databases", show: hasDbCards },
    { id: "sec-literature", label: "Literature", show: report.literature_supported_findings.length > 0 || report.citations.length > 0 },
    { id: "sec-checks", label: "Checks", show: checks.length > 0 || report.uncertainty_and_limitations.length > 0 },
  ].filter((j) => j.show);

  return (
    <article className="bm-animate-in space-y-6" aria-labelledby="report-heading">
      {/* Header Dossier Card */}
      <div className="bm-card-glow break-inside-avoid overflow-hidden rounded-2xl">
        <div className="p-6 sm:p-7">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-2">
              <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
                Analysis Dossier
              </p>
              <h2
                id="report-heading"
                className="bm-display text-2xl font-bold tracking-tight text-ink sm:text-3xl"
              >
                Research Report
              </h2>
              <div className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                <button
                  type="button"
                  onClick={handleCopyId}
                  className="bm-tabular inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-line bg-surface-muted px-2 py-0.5 font-mono text-ink transition hover:border-brand-soft-border hover:text-brand-ink"
                  title="Copy research ID"
                >
                  <span>{report.research_id}</span>
                  <span>{copied ? "✓" : "⧉"}</span>
                </button>
                <span>·</span>
                <span className="font-mono uppercase text-ink-secondary">{report.input_type}</span>
                <span>·</span>
                <span className="bm-tabular font-mono">v{envelope.report_version}</span>
                <span>·</span>
                <span className="font-mono">
                  {new Date(envelope.updated_at).toLocaleDateString(undefined, {
                    year: "numeric",
                    month: "short",
                    day: "numeric",
                  })}
                </span>
              </div>
              {report.research_question && (
                <p className="max-w-[74ch] pt-1 text-sm text-ink-secondary sm:text-[0.9375rem]">
                  <strong className="font-semibold text-ink">Question:</strong>{" "}
                  {report.research_question}
                </p>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-[0.68rem] font-semibold uppercase ${
                  report.verification_passed
                    ? "border-verified-border bg-verified-soft text-verified"
                    : "border-warning-border bg-warning-soft text-warning"
                }`}
              >
                <span aria-hidden="true">{report.verification_passed ? "✓" : "⚠"}</span>
                {report.verification_passed ? "Checks passed" : "Warnings flagged"}
              </span>
              {report.is_partial && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-danger-border bg-danger-soft px-3 py-1 font-mono text-[0.68rem] font-semibold uppercase text-danger">
                  <span aria-hidden="true">!</span>
                  Partial report
                </span>
              )}
            </div>
          </div>

          {/* Export Toolbar */}
          <div className="no-print mt-5 flex flex-wrap items-center gap-2 border-t border-line-subtle pt-4">
            <span className="mr-1 font-mono text-[0.65rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
              Export:
            </span>
            <button
              type="button"
              onClick={() => handleExport("pdf")}
              className="bm-btn-primary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold"
            >
              PDF
            </button>
            <button type="button" onClick={() => handleExport("csv")} className={exportButtonClass}>
              CSV (Excel)
            </button>
            <button type="button" onClick={() => handleExport("tsv")} className={exportButtonClass}>
              TSV
            </button>
            <button type="button" onClick={() => handleExport("md")} className={exportButtonClass}>
              Markdown (.md)
            </button>
            <button
              type="button"
              disabled={report.citations.length === 0}
              onClick={() => handleExport("bib")}
              className={exportButtonClass}
              title={
                report.citations.length === 0
                  ? "No citations in this report"
                  : "Download citations for Zotero, Mendeley, or LaTeX"
              }
            >
              BibTeX (.bib)
            </button>
            <button type="button" onClick={() => handleExport("json")} className={exportButtonClass}>
              JSON
            </button>
            {envelope.report_r2_key && (
              <button
                type="button"
                onClick={handleArchiveDownload}
                className={exportButtonClass}
                title="Open signed Cloudflare R2 archive copy (valid for 5 minutes)"
              >
                R2 Archive
              </button>
            )}
            <span aria-live="polite" className="ml-auto text-xs text-ink-muted">
              {exportNotice}
            </span>
          </div>

          {/* Quick Jump Pills */}
          {jumpLinks.length > 2 && (
            <nav
              aria-label="Report sections"
              className="no-print mt-3 flex flex-wrap gap-1.5"
            >
              {jumpLinks.map((j) => (
                <a
                  key={j.id}
                  href={`#${j.id}`}
                  className="rounded-full border border-line bg-surface-subtle/60 px-2.5 py-1 font-mono text-[0.65rem] text-ink-secondary transition hover:border-brand-soft-border hover:text-ink"
                >
                  {j.label}
                </a>
              ))}
            </nav>
          )}
        </div>
      </div>

      {/* At-a-Glance KPI Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {kpis.map((k) => (
          <div key={k.label} className="bm-card break-inside-avoid rounded-2xl px-4 py-3.5">
            <p className="font-mono text-[0.6rem] font-semibold uppercase tracking-[0.1em] text-ink-muted">
              {k.label}
            </p>
            <p className="bm-display bm-tabular mt-1 text-lg font-bold tracking-tight text-ink">
              {k.value}
            </p>
            <p className="mt-0.5 truncate text-[0.68rem] text-ink-muted" title={k.sub}>
              {k.sub}
            </p>
          </div>
        ))}
      </div>

      {/* Executive Synthesis */}
      <section
        id="sec-summary"
        className="scroll-mt-24 break-inside-avoid rounded-2xl border border-brand-soft-border bg-brand-soft p-6"
      >
        <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-brand-ink">
          Executive Synthesis
        </p>
        <h3 className="bm-display mt-1 text-lg font-bold text-ink">Plain-Language Summary</h3>
        <p className="mt-2.5 max-w-[78ch] whitespace-pre-wrap text-[0.95rem] leading-[1.72] text-ink-secondary">
          {report.interpretation}
        </p>
      </section>

      {/* Common Detail Across Every Mode: ABO / RhD Blood Group Detection */}
      <BloodGroupCard data={report.blood_group_detection} />

      {/* Multi-sequence Comparison (preserved intact) */}
      {report.comparison_data && (
        <ComparisonReportSection data={report.comparison_data} />
      )}

      {/* Species Identification Card (BLASTn + NCBI Taxonomy LCA + DNABERT-2 / NT-500M concordance) */}
      {report.species_identification && (
        <SpeciesIdCard data={report.species_identification} />
      )}

      {/* DNABERT-S Reference Panel + Translated ORF -> UniProt/GO Protein Card */}
      {(report.protein_analysis || report.species_panel_result) && (
        <ProteinFunctionCard
          protein={report.protein_analysis}
          speciesPanel={report.species_panel_result}
        />
      )}

      {/* Translated DNABERT-2 & NT-v2-500M Model Insights */}
      <ModelInsightsSection
        modelInsights={report.model_insights}
        computedResults={report.computed_results}
      />

      {/* Deterministic DNA Sequence Intelligence (composition, GC chart, motifs, ORFs) */}
      {seqProf && <SequenceProfileSection profile={seqProf} />}

      {/* Structured Primary Database Evidence Cards (BLASTn, ClinVar, gnomAD, VEP, AlphaGenome) */}
      <DatabaseEvidenceSection blast={report.blast_details} variants={variants} />

      {/* Literature Evidence Cards + Citations Table */}
      <section id="sec-literature" className="scroll-mt-24 space-y-4">
        <div>
          <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
            Retrieved Scientific Corpus
          </p>
          <h3 className="bm-display mt-0.5 text-lg font-bold tracking-tight text-ink">
            Literature Evidence
          </h3>
        </div>

        {report.literature_supported_findings.length === 0 ? (
          <div className="bm-card rounded-2xl p-5 text-sm text-ink-muted">
            No supporting paper passages were found in the saved library for this query. Try
            importing open-access papers via <strong>Knowledge Base → Europe PMC</strong>.
          </div>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {report.literature_supported_findings.map((line, i) => {
              const { idx, sourceLabel, excerpt, cit } = parseLiteratureCard(line, report.citations);
              return (
                <article
                  key={`${i}-${sourceLabel}`}
                  className="bm-card break-inside-avoid flex flex-col justify-between gap-3 rounded-2xl p-4"
                >
                  <div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="bm-tabular rounded-md bg-brand-soft px-2 py-0.5 font-mono text-[0.66rem] font-bold text-brand-ink">
                          [{idx ?? i + 1}]
                        </span>
                        <span className="truncate text-xs font-semibold text-ink">
                          {sourceLabel}
                        </span>
                      </div>
                      {cit?.rerank_score !== null && cit?.rerank_score !== undefined && (
                        <span className="bm-tabular font-mono text-[0.62rem] text-ink-muted">
                          rerank {cit.rerank_score.toFixed(2)}
                        </span>
                      )}
                    </div>
                    <p className="mt-2.5 text-xs leading-relaxed text-ink-secondary">{excerpt}</p>
                  </div>
                  {(cit?.section_title || cit?.page_start || cit?.doi || cit?.pmid) && (
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line-subtle pt-2 text-[0.66rem] text-ink-muted">
                      <span className="truncate">
                        {cit?.section_title ? cit.section_title : "Document"}
                        {cit?.page_start ? ` · p.${cit.page_start}` : ""}
                      </span>
                      <div className="flex gap-1.5">
                        {cit?.doi && (
                          <a
                            href={`https://doi.org/${encodeURIComponent(cit.doi)}`}
                            target="_blank"
                            rel="noreferrer"
                            className="rounded border border-brand-soft-border bg-brand-soft px-1.5 py-0.5 font-mono text-[0.62rem] text-brand-ink hover:underline"
                          >
                            DOI ↗
                          </a>
                        )}
                        {cit?.pmid && (
                          <a
                            href={`https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(cit.pmid)}/`}
                            target="_blank"
                            rel="noreferrer"
                            className="rounded border border-bio-border bg-bio-soft px-1.5 py-0.5 font-mono text-[0.62rem] text-bio-ink hover:underline"
                          >
                            PMID ↗
                          </a>
                        )}
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}

        {/* Full Citations Table */}
        {report.citations.length > 0 && (
          <div className="bm-card rounded-2xl p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h4 className="bm-display text-sm font-semibold tracking-tight text-ink">
                Source Citations Table
              </h4>
              <span className="bm-tabular font-mono text-xs text-ink-muted">
                {report.citations.length} source{report.citations.length === 1 ? "" : "s"}
              </span>
            </div>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-line bg-surface-subtle text-[0.68rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
                    <th className="py-2.5 pl-3 pr-3">#</th>
                    <th className="py-2.5 pr-4">Source</th>
                    <th className="py-2.5 pr-4">Section</th>
                    <th className="py-2.5 pr-4">Page</th>
                    <th className="py-2.5 pr-4">Links</th>
                    <th className="py-2.5 pr-4 text-right">RRF score</th>
                    <th className="py-2.5 pl-4 pr-3 text-right">Rerank score</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line-subtle text-ink-secondary">
                  {report.citations.map((cit) => {
                    const barPct = cit.rrf_score
                      ? Math.min(100, (cit.rrf_score / maxRrf) * 100)
                      : 0;
                    return (
                      <tr
                        key={`${cit.index}-${cit.source_key ?? "unknown"}`}
                        className="break-inside-avoid transition-colors hover:bg-surface-subtle/70"
                      >
                        <td className="bm-tabular py-2.5 pl-3 pr-3 font-mono text-xs text-ink-muted">
                          [{cit.index}]
                        </td>
                        <td className="py-2.5 pr-4 font-medium text-ink">
                          {cit.source_key ?? "Unknown"}
                        </td>
                        <td className="py-2.5 pr-4 text-xs">{cit.section_title ?? "—"}</td>
                        <td className="bm-tabular py-2.5 pr-4 font-mono text-xs">
                          {cit.page_start ?? "—"}
                        </td>
                        <td className="py-2.5 pr-4 text-xs">
                          <div className="flex flex-wrap gap-1.5">
                            {cit.doi && (
                              <a
                                href={`https://doi.org/${encodeURIComponent(cit.doi)}`}
                                target="_blank"
                                rel="noreferrer"
                                className="rounded border border-brand-soft-border bg-brand-soft px-1.5 py-0.5 font-mono text-[0.65rem] text-brand-ink hover:underline"
                              >
                                DOI
                              </a>
                            )}
                            {cit.pmid && (
                              <a
                                href={`https://pubmed.ncbi.nlm.nih.gov/${encodeURIComponent(cit.pmid)}/`}
                                target="_blank"
                                rel="noreferrer"
                                className="rounded border border-bio-border bg-bio-soft px-1.5 py-0.5 font-mono text-[0.65rem] text-bio-ink hover:underline"
                              >
                                PMID
                              </a>
                            )}
                            {!cit.doi && !cit.pmid && <span className="text-ink-muted">—</span>}
                          </div>
                        </td>
                        <td className="bm-tabular py-2.5 pr-4 text-right font-mono text-xs">
                          <div className="inline-flex flex-col items-end gap-1">
                            <span>
                              {cit.rrf_score !== null && cit.rrf_score !== undefined
                                ? cit.rrf_score.toFixed(4)
                                : "—"}
                            </span>
                            {cit.rrf_score !== null && cit.rrf_score !== undefined && (
                              <span className="h-1 w-14 overflow-hidden rounded-full bg-surface-muted">
                                <span
                                  className="block h-full rounded-full bg-brand"
                                  style={{ width: `${barPct}%` }}
                                />
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="bm-tabular py-2.5 pl-4 pr-3 text-right font-mono text-xs text-ink">
                          {cit.rerank_score !== null && cit.rerank_score !== undefined
                            ? cit.rerank_score.toFixed(4)
                            : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="mt-3 text-xs text-ink-muted">
              Search and rerank scores measure text relevance only — they are not probabilities of
              scientific truth.
            </p>
          </div>
        )}
      </section>

      {/* Deterministic Checks & Guardrails */}
      <section id="sec-checks" className="scroll-mt-24 space-y-4">
        {checks.length > 0 && (
          <div className="bm-card break-inside-avoid rounded-2xl p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="bm-display text-sm font-semibold tracking-tight text-ink">
                Deterministic Verification Checks
              </h3>
              <span className="bm-tabular font-mono text-xs text-ink-muted">
                {checks.filter((c) => c.passed).length} / {checks.length} passed
              </span>
            </div>
            <div className="mt-3 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {checks.map((c) => (
                <CheckBadge key={c.check_name} check={c} />
              ))}
            </div>
          </div>
        )}

        <div className="grid gap-4 lg:grid-cols-2">
          <SectionList
            title="Uncertainty & Limitations"
            tag="CHECK"
            accentClass="bg-warning"
            items={report.uncertainty_and_limitations}
            emptyText="No additional warnings were recorded."
          />
          <SectionList
            title="Recommended Next Research Steps"
            tag="ACTION"
            accentClass="bg-bio"
            items={nextSteps}
            emptyText="Cross-validate key findings directly against primary database links above."
          />
        </div>
      </section>

      {/* Collapsible Full Audit Log (preserves exact flat lists for reproducibility) */}
      <details className="bm-card group rounded-2xl p-5">
        <summary className="cursor-pointer list-none font-mono text-xs font-semibold uppercase tracking-[0.1em] text-ink-muted transition hover:text-ink">
          <span className="inline-flex items-center gap-2">
            <span aria-hidden="true" className="transition group-open:rotate-90">
              ▸
            </span>
            Raw Audit Trail (Database Facts &amp; Computed Signals)
          </span>
        </summary>
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <SectionList
            title="Database-Verified Facts"
            tag="DB"
            accentClass="bg-bio"
            items={report.database_annotated_facts}
            emptyText="No database records were matched for this request."
          />
          <SectionList
            title="Computed Model Signals"
            tag="MODEL"
            accentClass="bg-neural"
            items={report.computed_results}
            emptyText="No computational DNA model results were generated."
          />
        </div>
      </details>

      <aside className="break-inside-avoid rounded-2xl border border-line bg-surface-muted/70 p-4 text-xs leading-relaxed text-ink-secondary">
        <strong className="font-semibold text-ink">Research use only:</strong> {report.disclaimer}
      </aside>
    </article>
  );
}
