import { useState } from "react";
import type { ReportEnvelope } from "../api";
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
  accentClass,
  items,
  emptyText,
}: {
  title: string;
  accentClass: string;
  items: string[];
  emptyText: string;
}) {
  return (
    <section className="bm-card break-inside-avoid rounded-xl p-5">
      <div className="flex items-center gap-2.5">
        <span aria-hidden="true" className={`size-2 rounded-full ${accentClass}`} />
        <h3 className="text-sm font-semibold tracking-tight text-ink">{title}</h3>
      </div>
      {items.length === 0 ? (
        <p className="mt-3 text-sm text-ink-muted">{emptyText}</p>
      ) : (
        <ul className="mt-3.5 list-disc space-y-2.5 pl-5 text-sm leading-relaxed text-ink-secondary marker:text-line-input">
          {items.map((item, idx) => (
            <li key={`${idx}-${item.slice(0, 24)}`} className="max-w-[72ch]">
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
  const baseName = reportFileBase(envelope);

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

  const exportButtonClass =
    "bm-btn-secondary cursor-pointer rounded-lg px-2.5 py-1.5 text-xs font-medium disabled:cursor-not-allowed disabled:opacity-50";

  return (
    <article className="space-y-5" aria-labelledby="report-heading">
      <div className="bm-card break-inside-avoid overflow-hidden rounded-2xl">
        <div className="bm-accent-rule w-full" aria-hidden="true" />
        <div className="p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
                Analysis Dossier
              </p>
              <h2
                id="report-heading"
                className="bm-serif-display mt-1 text-2xl font-semibold tracking-tight text-ink"
              >
                Research Report
              </h2>
              <p className="mt-1.5 text-xs text-ink-muted">
                ID:{" "}
                <span className="bm-tabular rounded bg-surface-muted px-1.5 py-0.5 font-mono text-ink">
                  {report.research_id}
                </span>{" "}
                · Mode:{" "}
                <span className="font-medium capitalize text-ink-secondary">
                  {report.input_type}
                </span>{" "}
                · Version <span className="bm-tabular font-mono">{envelope.report_version}</span>
              </p>
              {report.research_question && (
                <p className="mt-2.5 max-w-[70ch] text-sm text-ink-secondary">
                  <strong className="font-semibold text-ink">Question:</strong>{" "}
                  {report.research_question}
                </p>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
                  report.verification_passed
                    ? "border-verified-border bg-verified-soft text-verified"
                    : "border-warning-border bg-warning-soft text-warning"
                }`}
              >
                <span aria-hidden="true">{report.verification_passed ? "✓" : "⚠"}</span>
                {report.verification_passed ? "Checks passed" : "Checks flagged warnings"}
              </span>
              {report.is_partial && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-danger-border bg-danger-soft px-3 py-1 text-xs font-semibold text-danger">
                  <span aria-hidden="true">!</span>
                  Partial report
                </span>
              )}
            </div>
          </div>

          <div className="no-print mt-5 flex flex-wrap items-center gap-2 border-t border-line-subtle pt-4">
            <span className="mr-1 font-mono text-[0.68rem] font-semibold uppercase tracking-[0.1em] text-ink-muted">
              Export:
            </span>
            <button
              type="button"
              onClick={() => handleExport("pdf")}
              className="bm-btn-primary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold"
            >
              PDF
            </button>
            <button
              type="button"
              onClick={() => handleExport("csv")}
              className={exportButtonClass}
            >
              CSV (Excel)
            </button>
            <button
              type="button"
              onClick={() => handleExport("tsv")}
              className={exportButtonClass}
            >
              TSV
            </button>
            <button
              type="button"
              onClick={() => handleExport("md")}
              className={exportButtonClass}
            >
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
            <button
              type="button"
              onClick={() => handleExport("json")}
              className={exportButtonClass}
            >
              JSON
            </button>
            <span aria-live="polite" className="ml-auto text-xs text-ink-muted">
              {exportNotice}
            </span>
          </div>
        </div>
      </div>

      <section className="break-inside-avoid rounded-2xl border border-brand-soft-border bg-brand-soft/65 p-6">
        <p className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-brand-ink">
          Executive Synthesis
        </p>
        <h3 className="bm-serif-display mt-1 text-lg font-semibold text-ink">
          Plain-Language Summary
        </h3>
        <p className="bm-serif-display mt-2.5 max-w-[70ch] whitespace-pre-wrap text-[1rem] leading-[1.68] text-ink-secondary">
          {report.interpretation}
        </p>
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        <SectionList
          title="Database-Verified Facts"
          accentClass="bg-bio"
          items={report.database_annotated_facts}
          emptyText="No database records were matched for this request."
        />
        <SectionList
          title="Computed Model Signals"
          accentClass="bg-brand"
          items={report.computed_results}
          emptyText="No computational DNA model results were generated."
        />
      </div>

      <SectionList
        title="Literature Evidence"
        accentClass="bg-ink-muted"
        items={report.literature_supported_findings}
        emptyText="No supporting paper passages were found in the saved library."
      />

      {report.citations.length > 0 && (
        <section className="bm-card rounded-xl p-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-sm font-semibold tracking-tight text-ink">Source Citations</h3>
            <span className="bm-tabular font-mono text-xs text-ink-muted">
              {report.citations.length} source{report.citations.length === 1 ? "" : "s"}
            </span>
          </div>
          <div className="mt-3.5 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-surface-subtle text-[0.7rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
                  <th className="py-2.5 pl-3 pr-4">#</th>
                  <th className="py-2.5 pr-4">Source</th>
                  <th className="py-2.5 pr-4">Section</th>
                  <th className="py-2.5 pr-4">Page</th>
                  <th className="py-2.5 pr-4 text-right">RRF score</th>
                  <th className="py-2.5 pl-4 pr-3 text-right">Rerank score</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle text-ink-secondary">
                {report.citations.map((cit) => (
                  <tr
                    key={`${cit.index}-${cit.source_key ?? "unknown"}`}
                    className="break-inside-avoid transition-colors hover:bg-surface-subtle/70"
                  >
                    <td className="bm-tabular py-2.5 pl-3 pr-4 font-mono text-xs text-ink-muted">
                      {cit.index}
                    </td>
                    <td className="py-2.5 pr-4 font-medium text-ink">
                      {cit.source_key ?? "Unknown"}
                    </td>
                    <td className="py-2.5 pr-4">{cit.section_title ?? "—"}</td>
                    <td className="bm-tabular py-2.5 pr-4 font-mono text-xs">
                      {cit.page_start ?? "—"}
                    </td>
                    <td className="bm-tabular py-2.5 pr-4 text-right font-mono text-xs">
                      {cit.rrf_score !== null && cit.rrf_score !== undefined
                        ? cit.rrf_score.toFixed(4)
                        : "—"}
                    </td>
                    <td className="bm-tabular py-2.5 pl-4 pr-3 text-right font-mono text-xs">
                      {cit.rerank_score !== null && cit.rerank_score !== undefined
                        ? cit.rerank_score.toFixed(4)
                        : "—"}
                    </td>
                  </tr>
                ))}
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
        accentClass="bg-warning"
        items={report.uncertainty_and_limitations}
        emptyText="No additional warnings were recorded."
      />

      <aside className="break-inside-avoid rounded-xl border border-line bg-surface-muted/80 p-4 text-xs leading-relaxed text-ink-secondary">
        <strong className="font-semibold text-ink">Research use only:</strong>{" "}
        {report.disclaimer}
      </aside>
    </article>
  );
}
