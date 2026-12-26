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
  items,
  emptyText,
}: {
  title: string;
  items: string[];
  emptyText: string;
}) {
  return (
    <section className="break-inside-avoid rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
      <h3 className="text-base font-semibold text-slate-900">{title}</h3>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-slate-500">{emptyText}</p>
      ) : (
        <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-slate-700">
          {items.map((item, idx) => (
            <li key={`${idx}-${item.slice(0, 24)}`}>{item}</li>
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
    "bm-btn-secondary rounded-lg px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed";

  return (
    <article className="space-y-5" aria-labelledby="report-heading">
      <div className="break-inside-avoid rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="report-heading" className="text-xl font-bold text-slate-900">
              Research Report
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              ID: <span className="font-mono text-slate-800">{report.research_id}</span> · Mode:{" "}
              <span className="capitalize">{report.input_type}</span> · Version{" "}
              {envelope.report_version}
            </p>
            {report.research_question && (
              <p className="mt-2 text-sm text-slate-700">
                <strong className="font-medium text-slate-900">Question:</strong>{" "}
                {report.research_question}
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <span
              className={`inline-flex items-center rounded-full px-3 py-1 text-xs font-medium ${
                report.verification_passed
                  ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200"
                  : "bg-amber-50 text-amber-800 ring-1 ring-amber-200"
              }`}
            >
              {report.verification_passed ? "Checks passed" : "Checks flagged warnings"}
            </span>
            {report.is_partial && (
              <span className="inline-flex items-center rounded-full bg-rose-50 px-3 py-1 text-xs font-medium text-rose-800 ring-1 ring-rose-200">
                Partial report
              </span>
            )}
          </div>
        </div>

        <div className="no-print mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
          <span className="mr-1 text-xs font-medium text-slate-600">Download report:</span>
          <button
            type="button"
            onClick={() => handleExport("pdf")}
            className="bm-btn-primary rounded-lg px-3 py-1.5 text-xs font-semibold cursor-pointer"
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
          <span aria-live="polite" className="ml-auto text-xs text-slate-500">
            {exportNotice}
          </span>
        </div>
      </div>

      <section className="break-inside-avoid rounded-xl border border-teal-200 bg-teal-50/50 p-5">
        <h3 className="text-base font-semibold text-teal-950">Plain-Language Summary</h3>
        <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
          {report.interpretation}
        </p>
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        <SectionList
          title="Database-Verified Facts"
          items={report.database_annotated_facts}
          emptyText="No database records were matched for this request."
        />
        <SectionList
          title="Computed Model Signals"
          items={report.computed_results}
          emptyText="No computational DNA model results were generated."
        />
      </div>

      <SectionList
        title="Literature Evidence"
        items={report.literature_supported_findings}
        emptyText="No supporting paper passages were found in the saved library."
      />

      {report.citations.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h3 className="text-base font-semibold text-slate-900">Source Citations</h3>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <th className="py-2 pr-4">#</th>
                  <th className="py-2 pr-4">Source</th>
                  <th className="py-2 pr-4">Section</th>
                  <th className="py-2 pr-4">Page</th>
                  <th className="py-2 pr-4">RRF score</th>
                  <th className="py-2">Rerank score</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {report.citations.map((cit) => (
                  <tr
                    key={`${cit.index}-${cit.source_key ?? "unknown"}`}
                    className="break-inside-avoid"
                  >
                    <td className="py-2 pr-4 font-mono text-xs">{cit.index}</td>
                    <td className="py-2 pr-4 font-medium">{cit.source_key ?? "Unknown"}</td>
                    <td className="py-2 pr-4">{cit.section_title ?? "—"}</td>
                    <td className="py-2 pr-4">{cit.page_start ?? "—"}</td>
                    <td className="py-2 pr-4 font-mono text-xs">
                      {cit.rrf_score !== null && cit.rrf_score !== undefined
                        ? cit.rrf_score.toFixed(4)
                        : "—"}
                    </td>
                    <td className="py-2 font-mono text-xs">
                      {cit.rerank_score !== null && cit.rerank_score !== undefined
                        ? cit.rerank_score.toFixed(4)
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Search and rerank scores measure text relevance only — they are not probabilities of scientific truth.
          </p>
        </section>
      )}

      <SectionList
        title="Uncertainty & Limitations"
        items={report.uncertainty_and_limitations}
        emptyText="No additional warnings were recorded."
      />

      <aside className="break-inside-avoid rounded-xl border border-slate-300 bg-slate-100 p-4 text-xs leading-relaxed text-slate-700">
        <strong className="font-semibold text-slate-900">Research use only:</strong>{" "}
        {report.disclaimer}
      </aside>
    </article>
  );
}
