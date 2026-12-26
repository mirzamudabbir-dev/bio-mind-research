import { useState } from "react";
import { fetchReportDownloadUrl, type ReportEnvelope } from "../api";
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
            <li key={`${idx}-${item.slice(0, 24)}`} className="max-w-[74ch]">
              {item}
            </li>
          ))}
        </ul>
      )}
    </section>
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

  const maxRrf = Math.max(
    0.0001,
    ...report.citations.map((c) => c.rrf_score ?? 0),
  );

  return (
    <article className="bm-animate-in space-y-5" aria-labelledby="report-heading">
      {/* Header Dossier Card */}
      <div className="bm-card-glow break-inside-avoid overflow-hidden rounded-2xl">
        <div className="bm-accent-rule w-full" aria-hidden="true" />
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
              </div>
              {report.research_question && (
                <p className="max-w-[72ch] pt-1 text-sm text-ink-secondary sm:text-[0.9375rem]">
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
        </div>
      </div>

      {/* Executive Synthesis */}
      <section className="break-inside-avoid rounded-2xl border border-brand-soft-border bg-brand-soft p-6">
        <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-brand-ink">
          Executive Synthesis
        </p>
        <h3 className="bm-display mt-1 text-lg font-bold text-ink">Plain-Language Summary</h3>
        <p className="mt-2.5 max-w-[72ch] whitespace-pre-wrap text-[0.95rem] leading-[1.7] text-ink-secondary">
          {report.interpretation}
        </p>
      </section>

      {/* Evidence Grid */}
      <div className="grid gap-4 md:grid-cols-2">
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

      <SectionList
        title="Literature Evidence"
        tag="RAG"
        accentClass="bg-brand"
        items={report.literature_supported_findings}
        emptyText="No supporting paper passages were found in the saved library."
      />

      {/* Citations Table with score bars & DOI/PMID outbound links */}
      {report.citations.length > 0 && (
        <section className="bm-card rounded-2xl p-6">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="bm-display text-base font-semibold tracking-tight text-ink">
              Source Citations
            </h3>
            <span className="bm-tabular font-mono text-xs text-ink-muted">
              {report.citations.length} source{report.citations.length === 1 ? "" : "s"}
            </span>
          </div>
          <div className="mt-4 overflow-x-auto">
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
                  const barPct = cit.rrf_score ? Math.min(100, (cit.rrf_score / maxRrf) * 100) : 0;
                  return (
                    <tr
                      key={`${cit.index}-${cit.source_key ?? "unknown"}`}
                      className="break-inside-avoid transition-colors hover:bg-surface-subtle/70"
                    >
                      <td className="bm-tabular py-3 pl-3 pr-3 font-mono text-xs text-ink-muted">
                        [{cit.index}]
                      </td>
                      <td className="py-3 pr-4 font-medium text-ink">
                        {cit.source_key ?? "Unknown"}
                      </td>
                      <td className="py-3 pr-4 text-xs">{cit.section_title ?? "—"}</td>
                      <td className="bm-tabular py-3 pr-4 font-mono text-xs">
                        {cit.page_start ?? "—"}
                      </td>
                      <td className="py-3 pr-4 text-xs">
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
                      <td className="bm-tabular py-3 pr-4 text-right font-mono text-xs">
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
                      <td className="bm-tabular py-3 pl-4 pr-3 text-right font-mono text-xs text-ink">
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
            Search and rerank scores measure text relevance only — they are not probabilities of scientific truth.
          </p>
        </section>
      )}

      <SectionList
        title="Uncertainty & Limitations"
        tag="CHECK"
        accentClass="bg-warning"
        items={report.uncertainty_and_limitations}
        emptyText="No additional warnings were recorded."
      />

      <aside className="break-inside-avoid rounded-2xl border border-line bg-surface-muted/70 p-4 text-xs leading-relaxed text-ink-secondary">
        <strong className="font-semibold text-ink">Research use only:</strong> {report.disclaimer}
      </aside>
    </article>
  );
}
