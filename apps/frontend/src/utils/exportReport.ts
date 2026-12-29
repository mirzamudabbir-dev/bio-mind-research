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

  if (report.blood_group_detection) {
    const bg = report.blood_group_detection;
    rows.push([
      ...common,
      "Blood Group Detection",
      1,
      `Status=${bg.status} | Confidence=${bg.confidence_level} | ABO=${bg.abo_call} | RhD=${bg.rhd_call} | Summary=${bg.summary}`,
      bg.method,
      "",
      "",
      "",
      "",
      "",
      "",
    ]);
  }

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

  if (report.blood_group_detection) {
    const bg = report.blood_group_detection;
    lines.push("## Blood Group Detection (Common Detail — ABO / RhD)");
    lines.push(`- **Status:** ${bg.status} (confidence: ${bg.confidence_level})`);
    lines.push(`- **ABO system:** ${bg.abo_call}`);
    lines.push(`- **RhD system:** ${bg.rhd_call}`);
    lines.push(`- **Summary:** ${bg.summary}`);
    lines.push(`- **Markers checked (${bg.markers_checked_count}):** ${bg.markers_checked.join(", ")}`);
    if (bg.isbt_genes_detected.length > 0) {
      lines.push(
        `- **ISBT genes:** ${bg.isbt_genes_detected.map((g) => `${g.gene} (${g.system})`).join(", ")}`,
      );
    }
    if (bg.ref_vs_alt_comparison) {
      lines.push(
        `- **Combined REF → ALT:** ${bg.ref_vs_alt_comparison.ref_abo_signal} → ${bg.ref_vs_alt_comparison.alt_abo_signal}`,
      );
    }
    if (bg.sequence_results.length > 0) {
      lines.push("");
      lines.push("| Sequence | Status | ABO Signal | RhD Signal | Markers |");
      lines.push("| --- | --- | --- | --- | --- |");
      for (const sr of bg.sequence_results) {
        lines.push(
          `| ${sr.label} | ${sr.status} | ${sr.abo_call} | ${sr.rhd_call} | ${sr.matched_rsids.join(", ") || "—"} |`,
        );
      }
    }
    if (bg.matched_markers.length > 0) {
      lines.push("");
      lines.push("| Marker | Gene | Match | Observed (+/tx) | Interpretation |");
      lines.push("| --- | --- | --- | --- | --- |");
      for (const m of bg.matched_markers) {
        const obs = m.observed_plus_allele
          ? `${m.observed_plus_allele}/${m.observed_transcript_allele ?? "—"}`
          : "—";
        lines.push(
          `| ${m.rsid} | ${m.gene} (${m.exon}) | ${m.matched_via} | ${obs} | ${m.interpretation} |`,
        );
      }
    }
    lines.push("");
  }

  if (report.species_panel_result) {
    const spn = report.species_panel_result;
    lines.push("## DNABERT-S Curated Species Panel");
    lines.push(`- **Status:** ${spn.status}`);
    lines.push(`- **Top species:** ${spn.top_species ?? "Out of panel"}${spn.top_similarity !== null ? ` (cosine ${spn.top_similarity.toFixed(4)})` : ""}`);
    lines.push(`- **Scope:** ${spn.scope_note}`);
    lines.push("");
  }

  if (report.protein_analysis?.status === "matched" && report.protein_analysis.best_match) {
    const pm = report.protein_analysis.best_match;
    lines.push("## Translated Protein & Function (UniProtKB/Swiss-Prot)");
    lines.push(`- **Accession:** ${pm.uniprot_accession} (${pm.protein_name ?? "unnamed"})`);
    lines.push(`- **Genes:** ${pm.gene_symbols.join(", ") || "—"}`);
    lines.push(`- **Organism:** ${pm.organism_name ?? "—"}${pm.taxid ? ` (taxid:${pm.taxid})` : ""}`);
    lines.push(`- **Frame / E-value:** ${pm.frame} (${pm.dna_start}–${pm.dna_end} bp) / ${pm.evalue.toExponential(2)}`);
    if (pm.function_summary) lines.push(`- **Function:** ${pm.function_summary}`);
    if (pm.domains.length > 0) lines.push(`- **Domains:** ${pm.domains.map((d) => `${d.database}:${d.id}`).join(", ")}`);
    if (pm.go_terms.length > 0) lines.push(`- **GO terms:** ${pm.go_terms.map((g) => `${g.id} ${g.term}`).join("; ")}`);
    lines.push("");
  }

  if (report.species_identification) {
    const sp = report.species_identification;
    lines.push("## Species Identification");
    lines.push(`- **Detected taxon:** ${sp.detected_name ?? "Unidentified"}${sp.detected_taxid ? ` (taxid:${sp.detected_taxid})` : ""}`);
    lines.push(`- **Status:** ${sp.status} (confidence: ${sp.confidence_level})`);
    lines.push(`- **Rank / Source:** ${sp.detected_rank ?? "—"} / ${sp.taxonomy_source}`);
    lines.push(`- **Method concordance:** ${sp.concordance.summary}`);
    if (sp.user_organism_check.status !== "not_provided") {
      lines.push(`- **User label check:** ${sp.user_organism_check.message}`);
    }
    if (sp.candidates.length > 0) {
      lines.push("");
      lines.push("| Species | Accession | BLAST ID% | Cov% | DNABERT-2 cos | NT-500M cos |");
      lines.push("| --- | --- | ---: | ---: | ---: | ---: |");
      for (const c of sp.candidates) {
        lines.push(
          `| ${c.scientific_name} | ${c.accession} | ${c.blast_identity_pct.toFixed(2)} | ${c.blast_coverage_pct.toFixed(1)} | ${c.dnabert2_cosine !== null ? c.dnabert2_cosine.toFixed(4) : "—"} | ${c.nt500m_cosine !== null ? c.nt500m_cosine.toFixed(4) : "—"} |`,
        );
      }
    }
    lines.push("");
  }

  if (report.comparison_data) {
    const cd = report.comparison_data;
    lines.push("## DNA Comparison Summary");
    lines.push(`- **Verdict:** ${cd.summary_verdict}`);
    lines.push(`- **Sequences compared:** ${cd.sequence_count} (${cd.distinct_sequence_count} unique)`);
    lines.push(`- **Length range:** ${cd.length_min}–${cd.length_max} bp`);
    lines.push(`- **GC% range:** ${cd.gc_min_pct}%–${cd.gc_max_pct}%`);
    if (cd.shared_kmer_jaccard_pct !== null) {
      lines.push(`- **Shared k-mer Jaccard:** ${cd.shared_kmer_jaccard_pct}%`);
    }
    lines.push("");
    lines.push("### Individual DNA Details");
    lines.push("| Label | Organism | Length (bp) | GC% | A/C/G/T/N | SHA-256 |");
    lines.push("| --- | --- | ---: | ---: | --- | --- |");
    for (const s of cd.sequences) {
      const bc = s.base_counts || {};
      lines.push(
        `| ${s.label} | ${s.organism ?? "—"} | ${s.length} | ${s.gc_content_pct} | ${bc.A ?? 0}/${bc.C ?? 0}/${bc.G ?? 0}/${bc.T ?? 0}/${bc.N ?? 0} | ${s.checksum_sha256.slice(0, 12)} |`,
      );
    }
    lines.push("");
    lines.push("### Pairwise Comparisons");
    lines.push("| Pair | Method | Identity% | Matches | Mismatches | Gaps | 9-mer Overlap% |");
    lines.push("| --- | --- | ---: | ---: | ---: | ---: | ---: |");
    for (const p of cd.pairwise) {
      lines.push(
        `| ${p.label_a} vs ${p.label_b} | ${p.alignment_method} | ${p.identity_pct} | ${p.matches} | ${p.mismatches} | ${p.gaps} | ${p.kmer_jaccard_pct} |`,
      );
    }
    lines.push("");
  }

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

  if (report.model_insights?.dnabert2 || report.model_insights?.nucleotide_transformer) {
    lines.push("## Translated DNA Model Insights");
    const d = report.model_insights.dnabert2;
    if (d) {
      lines.push(`### DNABERT-2 (${d.embedding_dim}-dim)`);
      if (d.headline) lines.push(`- **Headline:** ${d.headline}`);
      if (d.bp_per_token !== null && d.bp_per_token !== undefined) {
        lines.push(`- **BPE Compression:** ${d.bp_per_token.toFixed(2)} bp/token (${d.tokenization_label ?? "—"})`);
      }
      if (d.embedding_stats) {
        lines.push(
          `- **Signal Telemetry:** L2=${d.embedding_stats.l2_norm}, active_dims=${d.embedding_stats.active_dims_pct}%, top10_energy=${d.embedding_stats.top_10_energy_pct}% (${d.embedding_stats.signal_shape})`,
        );
      }
      if (d.variant_perturbation) {
        const vp = d.variant_perturbation;
        lines.push(
          `- **REF→ALT Shift (${vp.ref_base}>${vp.alt_base}):** ${vp.shift_tier} (cos_dist=${vp.cosine_distance.toFixed(5)}, rel_L2=${vp.relative_l2_pct.toFixed(1)}%)`,
        );
      }
      lines.push("");
    }
    const nt = report.model_insights.nucleotide_transformer;
    if (nt) {
      lines.push(`### Nucleotide Transformer v2 500M (${nt.embedding_dim}-dim)`);
      if (nt.headline) lines.push(`- **Headline:** ${nt.headline}`);
      if (nt.context_coverage_pct !== null && nt.context_coverage_pct !== undefined) {
        lines.push(`- **6-mer Coverage:** ${nt.context_coverage_pct.toFixed(1)}% (${nt.token_count ?? "—"} tokens)`);
      }
      if (nt.masked_lm_signal) {
        const ms = nt.masked_lm_signal;
        lines.push(
          `- **Masked-LM ΔLLR (${ms.ref_base}>${ms.alt_base}):** ${ms.llr_alt_minus_ref >= 0 ? "+" : ""}${ms.llr_alt_minus_ref.toFixed(3)} (${ms.constraint_tier})`,
        );
      }
      if (nt.variant_perturbation) {
        const vp = nt.variant_perturbation;
        lines.push(
          `- **REF→ALT Shift (${vp.ref_base}>${vp.alt_base}):** ${vp.shift_tier} (cos_dist=${vp.cosine_distance.toFixed(5)}, rel_L2=${vp.relative_l2_pct.toFixed(1)}%)`,
        );
      }
      lines.push("");
    }
  }

  if (report.sequence_profile) {
    const sp = report.sequence_profile;
    lines.push("## DNA Sequence Intelligence");
    lines.push(`- **Length:** ${sp.length_bp} bp`);
    lines.push(`- **GC / AT:** ${sp.gc_content_pct}% / ${sp.at_content_pct}% (GC skew ${sp.gc_skew})`);
    lines.push(`- **CpG O/E:** ${sp.cpg_obs_exp_ratio} (${sp.cpg_count} sites${sp.cpg_island_like ? ", CpG-island-like" : ""})`);
    lines.push(`- **Shannon Entropy:** ${sp.shannon_entropy_bits} bits (${sp.complexity_tier})`);
    if (sp.estimated_tm_c !== null) {
      lines.push(`- **Estimated Tm:** ${sp.estimated_tm_c} °C (${sp.tm_method})`);
    }
    if (sp.orfs.length > 0) {
      const top = sp.orfs[0];
      lines.push(`- **Longest ORF:** frame ${top.frame} (${top.start_pos}–${top.end_pos}, ${top.length_bp} bp / ${top.length_aa} aa)`);
    }
    lines.push("");
  }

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

  if (report.next_steps && report.next_steps.length > 0) {
    appendList(
      "Recommended Next Research Steps",
      report.next_steps,
      "None.",
    );
  }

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
