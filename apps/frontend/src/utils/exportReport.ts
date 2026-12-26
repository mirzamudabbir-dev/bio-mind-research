import type { ReportEnvelope } from "../api";

function safeSlug(raw: string): string {
  return (raw || "report").replace(/[^a-zA-Z0-9_-]+/g, "_").slice(0, 64);
}

/**
 * Neutralize spreadsheet formula injection (=, +, -, @, tab, CR) when exporting
 * text fields for Excel/Sheets, while preserving normal numbers.
 */
function escapeDelimited(value: unknown, delimiter: "," | "\t"): string {
  if (value === null || value === undefined) return "";
  let text = String(value);
  if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) {
    text = `'${text}`;
  }
  const needsQuotes =
    text.includes(delimiter) || text.includes('"') || text.includes("\n") || text.includes("\r");
  if (!needsQuotes) return text;
  return `"${text.replace(/"/g, '""')}"`;
}

function buildRows(envelope: ReportEnvelope): Array<Array<string | number | boolean>> {
  const { report } = envelope;
  const rows: Array<Array<string | number | boolean>> = [];
  const common = [
    report.research_id,
    report.input_type,
    envelope.report_version,
    report.verification_passed,
    report.is_partial,
    envelope.updated_at,
  ];

  rows.push([
    ...common,
    "Research Question",
    1,
    report.research_question,
    "",
    "",
    "",
    "",
    "",
    "",
    "",
  ]);

  rows.push([
    ...common,
    "Plain-Language Summary",
    1,
    report.interpretation,
    "",
    "",
    "",
    "",
    "",
    "",
    "",
  ]);

  report.database_annotated_facts.forEach((item, idx) => {
    rows.push([...common, "Database-Verified Facts", idx + 1, item, "", "", "", "", "", "", ""]);
  });
  report.computed_results.forEach((item, idx) => {
    rows.push([...common, "Computed Model Signals", idx + 1, item, "", "", "", "", "", "", ""]);
  });
  report.literature_supported_findings.forEach((item, idx) => {
    rows.push([...common, "Literature Evidence", idx + 1, item, "", "", "", "", "", "", ""]);
  });
  report.citations.forEach((cit) => {
    rows.push([
      ...common,
      "Source Citation",
      cit.index,
      cit.section_title ?? "",
      cit.source_key ?? "",
      cit.section_title ?? "",
      cit.page_start ?? "",
      cit.doi ?? "",
      cit.pmid ?? "",
      cit.rrf_score !== null && cit.rrf_score !== undefined ? cit.rrf_score.toFixed(4) : "",
      cit.rerank_score !== null && cit.rerank_score !== undefined ? cit.rerank_score.toFixed(4) : "",
    ]);
  });
  report.uncertainty_and_limitations.forEach((item, idx) => {
    rows.push([...common, "Uncertainty & Limitations", idx + 1, item, "", "", "", "", "", "", ""]);
  });
  rows.push([...common, "Disclaimer", 1, report.disclaimer, "", "", "", "", "", "", ""]);

  return rows;
}

const TABULAR_HEADERS = [
  "Research_ID",
  "Input_Type",
  "Report_Version",
  "Verification_Passed",
  "Is_Partial",
  "Updated_At",
  "Section",
  "Item_Index",
  "Content",
  "Source_Key",
  "Section_Title",
  "Page",
  "DOI",
  "PMID",
  "RRF_Score",
  "Rerank_Score",
];

function serializeDelimited(envelope: ReportEnvelope, delimiter: "," | "\t"): string {
  const headerLine = TABULAR_HEADERS.map((h) => escapeDelimited(h, delimiter)).join(delimiter);
  const bodyLines = buildRows(envelope).map((row) =>
    row.map((cell) => escapeDelimited(cell, delimiter)).join(delimiter),
  );
  // UTF-8 BOM helps Microsoft Excel detect UTF-8 characters properly on open.
  return "\uFEFF" + [headerLine, ...bodyLines].join("\r\n") + "\r\n";
}

export function buildReportCsv(envelope: ReportEnvelope): string {
  return serializeDelimited(envelope, ",");
}

export function buildReportTsv(envelope: ReportEnvelope): string {
  return serializeDelimited(envelope, "\t");
}

export function buildReportJson(envelope: ReportEnvelope): string {
  return JSON.stringify(envelope, null, 2) + "\n";
}

export function buildReportMarkdown(envelope: ReportEnvelope): string {
  const { report } = envelope;
  const lines: string[] = [
    `# BioMind Research Report — ${report.research_id}`,
    "",
    `- **Input mode:** ${report.input_type}`,
    `- **Version:** ${envelope.report_version}`,
    `- **Updated:** ${envelope.updated_at}`,
    `- **Verification:** ${report.verification_passed ? "Checks passed" : "Checks flagged warnings"}`,
    `- **Partial report:** ${report.is_partial ? "Yes" : "No"}`,
    "",
    "## Research Question",
    report.research_question || "—",
    "",
    "## Plain-Language Summary",
    report.interpretation || "—",
    "",
  ];

  const appendList = (heading: string, items: string[], fallback: string) => {
    lines.push(`## ${heading}`);
    if (items.length === 0) {
      lines.push(fallback);
    } else {
      items.forEach((item) => lines.push(`- ${item}`));
    }
    lines.push("");
  };

  appendList(
    "Database-Verified Facts",
    report.database_annotated_facts,
    "No database records were matched for this request.",
  );
  appendList(
    "Computed Model Signals",
    report.computed_results,
    "No computational DNA model results were generated.",
  );
  appendList(
    "Literature Evidence",
    report.literature_supported_findings,
    "No supporting paper passages were found in the saved library.",
  );

  if (report.citations.length > 0) {
    lines.push("## Source Citations");
    lines.push("| # | Source | Section | Page | DOI | PMID | RRF | Rerank |");
    lines.push("| --- | --- | --- | --- | --- | --- | --- | --- |");
    for (const c of report.citations) {
      const rrf = c.rrf_score !== null && c.rrf_score !== undefined ? c.rrf_score.toFixed(4) : "—";
      const rr =
        c.rerank_score !== null && c.rerank_score !== undefined ? c.rerank_score.toFixed(4) : "—";
      lines.push(
        `| ${c.index} | ${c.source_key ?? "Unknown"} | ${c.section_title ?? "—"} | ${
          c.page_start ?? "—"
        } | ${c.doi ?? "—"} | ${c.pmid ?? "—"} | ${rrf} | ${rr} |`,
      );
    }
    lines.push("");
    lines.push(
      "_Search and rerank scores measure text relevance only — not probabilities of scientific truth._",
    );
    lines.push("");
  }

  appendList(
    "Uncertainty & Limitations",
    report.uncertainty_and_limitations,
    "No additional warnings were recorded.",
  );

  lines.push("---");
  lines.push(`**Research use only:** ${report.disclaimer}`);
  lines.push("");
  return lines.join("\n");
}

function escapeBibtex(value: string): string {
  return value.replace(/[{}]/g, "");
}

export function buildReportBibtex(envelope: ReportEnvelope): string {
  const { report } = envelope;
  const entries = report.citations.map((c) => {
    const keyBase = c.pmid
      ? `pmid_${c.pmid}`
      : c.doi
        ? `doi_${safeSlug(c.doi)}`
        : `${safeSlug(report.research_id)}_ref_${c.index}`;
    const fields: string[] = [
      `  title = {${escapeBibtex(c.section_title || c.source_key || `Source ${c.index}`)}}`,
      `  note = {BioMind source: ${escapeBibtex(c.source_key ?? "Unknown")}${
        c.page_start ? `, page ${c.page_start}` : ""
      } (Report ${escapeBibtex(report.research_id)})}`,
    ];
    if (c.doi) fields.push(`  doi = {${escapeBibtex(c.doi)}}`);
    if (c.pmid) fields.push(`  pmid = {${escapeBibtex(c.pmid)}}`);
    return `@misc{${keyBase},\n${fields.join(",\n")}\n}`;
  });
  return entries.join("\n\n") + (entries.length > 0 ? "\n" : "");
}

export function reportFileBase(envelope: ReportEnvelope): string {
  return `biomind-report-${safeSlug(envelope.report.research_id)}`;
}

export function downloadTextFile(filename: string, content: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function printReportAsPdf(researchId: string): void {
  const previousTitle = document.title;
  document.title = `BioMind_Report_${safeSlug(researchId)}`;
  try {
    window.print();
  } finally {
    window.setTimeout(() => {
      document.title = previousTitle;
    }, 300);
  }
}
