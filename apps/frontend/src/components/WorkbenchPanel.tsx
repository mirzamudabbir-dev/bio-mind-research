import { Suspense, lazy, useId, useMemo, useRef } from "react";
import type {
  InputMode,
  JobEvent,
  ProjectSummary,
  ReportEnvelope,
  ResearchStatusResponse,
  VariantFormat,
} from "../api";
import { DnaCardLoader } from "./DnaCardLoader";
import { ThemeSelect } from "./ThemeSelect";

const ReportView = lazy(() =>
  import("./ReportView").then((m) => ({ default: m.ReportView })),
);

const MODES: Array<{ id: InputMode; label: string; help: string; code: string }> = [
  { id: "sequence", label: "DNA Sequence", help: "Plain letters or FASTA text", code: "SEQ" },
  { id: "variant", label: "Genetic Change", help: "rsID, HGVS text, or map position", code: "VAR" },
  { id: "combined", label: "Both Combined", help: "Check a DNA snippet and change together", code: "MIX" },
  { id: "compare", label: "Compare DNA", help: "Compare 2+ DNA sequences side by side", code: "CMP" },
];

export interface CompareSeqDraft {
  id: string;
  label: string;
  organism: string;
  sequence: string;
}

function splitMultiFasta(raw: string): CompareSeqDraft[] {
  const lines = raw.split(/\r?\n/);
  const blocks: Array<{ header: string; body: string[] }> = [];
  let current: { header: string; body: string[] } | null = null;
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    if (trimmed.startsWith(">")) {
      if (current) blocks.push(current);
      current = { header: trimmed.slice(1).trim(), body: [] };
    } else if (current) {
      current.body.push(trimmed);
    } else {
      current = { header: "", body: [trimmed] };
    }
  }
  if (current) blocks.push(current);
  return blocks
    .filter((b) => b.body.length > 0)
    .slice(0, 20)
    .map((b, i) => ({
      id: `mf-${Date.now()}-${i}`,
      label: b.header ? b.header.slice(0, 48) : `Sequence ${i + 1}`,
      organism: "",
      sequence: b.header ? `>${b.header}\n${b.body.join("\n")}` : b.body.join("\n"),
    }));
}

const VARIANT_FORMATS: Array<{ id: VariantFormat; label: string }> = [
  { id: "rsid", label: "Database ID (rsID)" },
  { id: "hgvs", label: "Change text (HGVS)" },
  { id: "genomic", label: "Map position" },
];

export interface WorkbenchPanelProps {
  mode: InputMode;
  onModeChange: (m: InputMode) => void;
  question: string;
  onQuestionChange: (v: string) => void;
  sequence: string;
  onSequenceChange: (v: string) => void;
  seqFormat: "raw" | "fasta" | "auto";
  onSeqFormatChange: (v: "raw" | "fasta" | "auto") => void;
  seqOrganism: string;
  onSeqOrganismChange: (v: string) => void;
  seqAssembly: string;
  onSeqAssemblyChange: (v: string) => void;
  seqChromosome: string;
  onSeqChromosomeChange: (v: string) => void;
  seqStartPos: string;
  onSeqStartPosChange: (v: string) => void;
  seqStrand: "" | "+" | "-";
  onSeqStrandChange: (v: "" | "+" | "-") => void;
  variantFormat: VariantFormat;
  onVariantFormatChange: (v: VariantFormat) => void;
  rsid: string;
  onRsidChange: (v: string) => void;
  hgvs: string;
  onHgvsChange: (v: string) => void;
  varOrganism: string;
  onVarOrganismChange: (v: string) => void;
  varAssembly: string;
  onVarAssemblyChange: (v: string) => void;
  chromosome: string;
  onChromosomeChange: (v: string) => void;
  position: string;
  onPositionChange: (v: string) => void;
  refAllele: string;
  onRefAlleleChange: (v: string) => void;
  altAllele: string;
  onAltAlleleChange: (v: string) => void;
  editableProjects: ProjectSummary[];
  selectedProjectId: string;
  onSelectedProjectIdChange: (v: string) => void;
  errors: Record<string, string>;
  submitError: string | null;
  submitting: boolean;
  onClearError: (field: string) => void;
  onClearAllErrors: () => void;
  onSubmit: (e: React.FormEvent) => void;
  firstErrorRef: React.RefObject<HTMLDivElement | null>;
  jobStatus: ResearchStatusResponse | null;
  events: JobEvent[];
  report: ReportEnvelope | null;
  onCancelJob: () => void;
  onOpenFullReport: () => void;
  onApplySamplePreset: (preset: "fasta" | "rsid" | "genomic" | "compare") => void;
  compareSequences: CompareSeqDraft[];
  onCompareSequencesChange: (items: CompareSeqDraft[]) => void;
}

const ERROR_FIELD_ANCHOR: Record<string, string> = {
  question: "question-input",
  sequence: "dna-input",
  rsid: "rsid-input",
  hgvs: "hgvs-input",
  varOrganism: "var-org",
  varAssembly: "var-assembly",
  chromosome: "chr-input",
  position: "pos-input",
  refAllele: "ref-input",
  altAllele: "alt-input",
};

function analyzeSequence(raw: string) {
  const lines = raw.split(/\r?\n/);
  const headers: string[] = [];
  const bodyParts: string[] = [];
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    if (trimmed.startsWith(">")) headers.push(trimmed.slice(1).trim());
    else bodyParts.push(trimmed);
  }
  const clean = bodyParts.join("").replace(/\s+/g, "").toUpperCase();
  let a = 0, t = 0, c = 0, g = 0, n = 0, invalid = 0;
  for (const ch of clean) {
    if (ch === "A") a++;
    else if (ch === "T") t++;
    else if (ch === "C") c++;
    else if (ch === "G") g++;
    else if (ch === "N") n++;
    else invalid++;
  }
  const total = clean.length;
  const known = a + t + c + g;
  const gcPct = known > 0 ? ((g + c) / known) * 100 : 0;
  return {
    total,
    a,
    t,
    c,
    g,
    n,
    invalid,
    gcPct,
    isFasta: headers.length > 0,
    headerPreview: headers[0] || null,
    sampleStrip: clean.slice(0, 64),
  };
}

export function WorkbenchPanel(props: WorkbenchPanelProps) {
  const formTitleId = useId();
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const needsSequence = props.mode === "sequence" || props.mode === "combined";
  const needsVariant = props.mode === "variant" || props.mode === "combined";
  const isCompare = props.mode === "compare";

  const seqStats = useMemo(() => analyzeSequence(props.sequence), [props.sequence]);
  const compareTelemetry = useMemo(() => {
    const stats = props.compareSequences.map((item) => analyzeSequence(item.sequence));
    const nonEmpty = stats.filter((s) => s.total > 0);
    const totalBp = nonEmpty.reduce((acc, s) => acc + s.total, 0);
    const invalidCount = stats.filter((s) => s.invalid > 0).length;
    const lengths = nonEmpty.map((s) => s.total);
    const equalLen = lengths.length >= 2 && new Set(lengths).size === 1;
    return { stats, count: props.compareSequences.length, filled: nonEmpty.length, totalBp, invalidCount, equalLen };
  }, [props.compareSequences]);

  const handleMultiFastaFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const parsed = splitMultiFasta(await file.text());
    if (parsed.length >= 2) {
      props.onCompareSequencesChange(parsed);
      props.onClearError("compare");
    }
    event.target.value = "";
  };

  const updateCompareItem = (id: string, patch: Partial<CompareSeqDraft>) => {
    props.onCompareSequencesChange(
      props.compareSequences.map((item) => (item.id === id ? { ...item, ...patch } : item)),
    );
    props.onClearError("compare");
  };

  const addCompareItem = () => {
    if (props.compareSequences.length >= 20) return;
    const nextNum = props.compareSequences.length + 1;
    props.onCompareSequencesChange([
      ...props.compareSequences,
      { id: `cmp-${Date.now()}-${nextNum}`, label: `Sequence ${nextNum}`, organism: "", sequence: "" },
    ]);
  };

  const removeCompareItem = (id: string) => {
    if (props.compareSequences.length <= 2) return;
    props.onCompareSequencesChange(props.compareSequences.filter((item) => item.id !== id));
  };

  const handleTabKeyDown = (event: React.KeyboardEvent, idx: number) => {
    let nextIdx: number | null = null;
    if (event.key === "ArrowRight") nextIdx = (idx + 1) % MODES.length;
    if (event.key === "ArrowLeft") nextIdx = (idx - 1 + MODES.length) % MODES.length;
    if (nextIdx !== null) {
      event.preventDefault();
      props.onModeChange(MODES[nextIdx].id);
      tabRefs.current[nextIdx]?.focus();
    }
  };

  const handleFastaFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    props.onSequenceChange(await file.text());
    props.onSeqFormatChange("auto");
    props.onClearError("sequence");
  };

  const errorEntries = Object.entries(props.errors);
  const jobActive = props.jobStatus?.status === "queued" || props.jobStatus?.status === "running";

  return (
    <div className="bm-animate-in space-y-6">
      <div className="grid gap-6 xl:grid-cols-12">
        {/* Main Input Form Column */}
        <section className="no-print bm-card-glow overflow-hidden rounded-2xl xl:col-span-8">
          <div className="p-6 sm:p-7">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
                  Input Contract
                </p>
                <h2 id={formTitleId} className="bm-display mt-0.5 text-xl font-bold tracking-tight text-ink">
                  Configure Research Run
                </h2>
              </div>

              {props.editableProjects.length > 0 && (
                <div className="flex items-center gap-2 text-xs">
                  <label htmlFor="save-scope" className="font-medium text-ink-secondary">
                    Scope:
                  </label>
                  <ThemeSelect
                    id="save-scope"
                    compact
                    value={props.selectedProjectId}
                    onChange={props.onSelectedProjectIdChange}
                    className="min-w-44"
                    options={[
                      { value: "", label: "Personal (only me)", hint: "Private workspace" },
                      ...props.editableProjects.map((p) => ({
                        value: String(p.id),
                        label: `Project: ${p.name}`,
                        hint: `${p.role} access`,
                      })),
                    ]}
                  />
                </div>
              )}
            </div>

            {/* Mode Selector */}
            <div
              role="tablist"
              aria-label="Input type"
              className="mt-5 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4"
            >
              {MODES.map((item, idx) => {
                const selected = props.mode === item.id;
                return (
                  <button
                    key={item.id}
                    ref={(el) => {
                      tabRefs.current[idx] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`tab-${item.id}`}
                    aria-selected={selected}
                    tabIndex={selected ? 0 : -1}
                    onKeyDown={(e) => handleTabKeyDown(e, idx)}
                    onClick={() => {
                      props.onModeChange(item.id);
                      props.onClearAllErrors();
                    }}
                    className={`cursor-pointer rounded-xl border px-4 py-3.5 text-left transition ${
                      selected
                        ? "border-brand bg-brand-soft text-brand-ink ring-1 ring-brand"
                        : "border-line bg-surface-subtle text-ink-secondary hover:border-line-input-hover hover:bg-surface-muted/70"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-semibold">{item.label}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 font-mono text-[0.6rem] font-semibold tracking-[0.08em] ${
                          selected ? "bg-brand/15 text-brand-ink" : "bg-surface-muted text-ink-muted"
                        }`}
                      >
                        {item.code}
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-ink-muted">{item.help}</div>
                  </button>
                );
              })}
            </div>

            {/* Format Presets */}
            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line-subtle pt-4">
              <span className="font-mono text-[0.65rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                Load format example:
              </span>
              {(
                [
                  ["fasta", "Sample FASTA"],
                  ["compare", "Sample Pair"],
                  ["rsid", "rsID Format"],
                  ["genomic", "GRCh38 Coordinate"],
                ] as const
              ).map(([preset, label]) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => props.onApplySamplePreset(preset)}
                  className="cursor-pointer rounded-full border border-line bg-surface-subtle px-2.5 py-1 font-mono text-[0.68rem] text-ink-secondary transition hover:border-brand-soft-border hover:bg-brand-soft hover:text-brand-ink"
                >
                  + {label}
                </button>
              ))}
            </div>

            <form
              aria-labelledby={formTitleId}
              onSubmit={props.onSubmit}
              noValidate
              className="mt-6 space-y-6"
            >
              {/* Multi-error summary banner */}
              {errorEntries.length > 0 && (
                <div
                  ref={props.firstErrorRef}
                  tabIndex={-1}
                  role="alert"
                  className="rounded-xl border border-danger-border bg-danger-soft p-4 text-sm text-danger"
                >
                  <div className="flex items-center gap-2 font-semibold">
                    <span aria-hidden="true">!</span>
                    <span>
                      Please fix {errorEntries.length} field{errorEntries.length === 1 ? "" : "s"} before submitting:
                    </span>
                  </div>
                  <ul className="mt-2 list-disc space-y-1 pl-6 text-xs">
                    {errorEntries.map(([field, msg]) => (
                      <li key={field}>
                        {ERROR_FIELD_ANCHOR[field] ? (
                          <button
                            type="button"
                            onClick={() => document.getElementById(ERROR_FIELD_ANCHOR[field])?.focus()}
                            className="cursor-pointer underline decoration-danger/50 underline-offset-2 hover:decoration-danger"
                          >
                            {msg}
                          </button>
                        ) : (
                          msg
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {props.submitError && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-danger-border bg-danger-soft p-3.5 text-sm text-danger"
                >
                  <span aria-hidden="true" className="font-bold">!</span>
                  <span>{props.submitError}</span>
                </div>
              )}

              {isCompare && (
                <fieldset className="space-y-4 rounded-xl border border-line bg-surface-subtle/50 p-5">
                  <legend className="rounded-md border border-line bg-surface px-2.5 py-0.5 font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
                    DNA Sequences to Compare (2–20)
                  </legend>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <p className="text-ink-muted">
                      Enter 2 or more sequences (plain A/C/G/T/N or single FASTA), or import a multi-FASTA file.
                    </p>
                    <label className="bm-btn-secondary inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium">
                      <span>Import Multi-FASTA</span>
                      <input
                        type="file"
                        accept=".fa,.fasta,.fna,.txt"
                        onChange={handleMultiFastaFile}
                        className="sr-only"
                      />
                    </label>
                  </div>

                  {props.errors.compare && (
                    <p className="text-xs font-medium text-danger">Error: {props.errors.compare}</p>
                  )}

                  <div className="space-y-3">
                    {props.compareSequences.map((item, idx) => {
                      const st = compareTelemetry.stats[idx];
                      return (
                        <div
                          key={item.id}
                          className="space-y-2.5 rounded-xl border border-line bg-surface p-4"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.08em] text-brand-ink">
                              DNA #{idx + 1}
                            </span>
                            <div className="flex items-center gap-2 text-[0.68rem] font-mono text-ink-muted">
                              {st && st.total > 0 && (
                                <span className={st.invalid > 0 ? "text-danger" : "text-ink-secondary"}>
                                  {st.total} bp · GC {st.gcPct.toFixed(1)}%
                                  {st.invalid > 0 ? ` · ${st.invalid} invalid` : ""}
                                </span>
                              )}
                              {props.compareSequences.length > 2 && (
                                <button
                                  type="button"
                                  onClick={() => removeCompareItem(item.id)}
                                  className="cursor-pointer rounded-md border border-line px-2 py-0.5 text-[0.65rem] text-danger hover:bg-danger-soft"
                                >
                                  Remove
                                </button>
                              )}
                            </div>
                          </div>

                          <div className="grid gap-3 sm:grid-cols-2">
                            <input
                              value={item.label}
                              onChange={(e) => updateCompareItem(item.id, { label: e.target.value })}
                              placeholder={`Label (e.g. Species ${idx + 1})`}
                              aria-label={`Label for DNA sequence ${idx + 1}`}
                              className="bm-input text-xs"
                            />
                            <input
                              value={item.organism}
                              onChange={(e) => updateCompareItem(item.id, { organism: e.target.value })}
                              placeholder="Species / organism (optional)"
                              aria-label={`Organism for DNA sequence ${idx + 1}`}
                              className="bm-input text-xs"
                            />
                          </div>

                          <textarea
                            rows={3}
                            value={item.sequence}
                            onChange={(e) => updateCompareItem(item.id, { sequence: e.target.value })}
                            placeholder={`>sequence_${idx + 1}\nATGGAGGAGCCGCAGTCAGATCCT...`}
                            aria-label={`DNA letters for sequence ${idx + 1}`}
                            autoCapitalize="none"
                            autoCorrect="off"
                            spellCheck={false}
                            className="bm-input bm-dna-field text-[0.8rem]"
                          />
                        </div>
                      );
                    })}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                    <button
                      type="button"
                      disabled={props.compareSequences.length >= 20}
                      onClick={addCompareItem}
                      className="bm-btn-secondary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      + Add DNA Sequence
                    </button>
                    <span className="font-mono text-[0.68rem] text-ink-muted">
                      {props.compareSequences.length} / 20 sequences
                    </span>
                  </div>
                </fieldset>
              )}

              {needsSequence && (
                <fieldset className="space-y-4 rounded-xl border border-line bg-surface-subtle/50 p-5">
                  <legend className="rounded-md border border-line bg-surface px-2.5 py-0.5 font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
                    DNA Sequence
                  </legend>
                  <div className="space-y-1.5">
                    <label htmlFor="dna-input" className="block text-sm font-medium text-ink">
                      DNA letters or FASTA text <span aria-hidden="true" className="text-danger">*</span>
                    </label>
                    <p id="dna-hint" className="text-xs text-ink-muted">
                      Paste A, C, G, T (or N for unknown). FASTA title lines starting with &gt; are accepted.
                    </p>
                    <textarea
                      id="dna-input"
                      rows={5}
                      value={props.sequence}
                      onChange={(e) => {
                        props.onSequenceChange(e.target.value);
                        props.onClearError("sequence");
                      }}
                      aria-invalid={Boolean(props.errors.sequence)}
                      aria-describedby="dna-hint"
                      autoCapitalize="none"
                      autoCorrect="off"
                      spellCheck={false}
                      className="bm-input bm-dna-field text-[0.8125rem]"
                      placeholder=">optional_header&#10;ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAG..."
                    />
                    {props.errors.sequence && (
                      <p className="text-xs font-medium text-danger">Error: {props.errors.sequence}</p>
                    )}
                  </div>

                  <div className="grid gap-4 sm:grid-cols-3">
                    <div className="space-y-1.5">
                      <label htmlFor="seq-file" className="block text-xs font-medium text-ink-secondary">
                        Or load FASTA / TXT file
                      </label>
                      <input
                        id="seq-file"
                        type="file"
                        accept=".fa,.fasta,.txt"
                        onChange={handleFastaFile}
                        className="block w-full text-xs text-ink-muted file:mr-2.5 file:px-3 file:py-2 file:text-xs"
                      />
                    </div>
                    <div className="space-y-1.5">
                      <label htmlFor="seq-org" className="block text-xs font-medium text-ink-secondary">
                        Species (optional)
                      </label>
                      <input
                        id="seq-org"
                        value={props.seqOrganism}
                        onChange={(e) => props.onSeqOrganismChange(e.target.value)}
                        placeholder="Homo sapiens"
                        className="bm-input"
                      />
                    </div>
                    <div className="space-y-1.5">
                      <label htmlFor="seq-assembly" className="block text-xs font-medium text-ink-secondary">
                        Genome map version (optional)
                      </label>
                      <ThemeSelect
                        id="seq-assembly"
                        value={props.seqAssembly}
                        onChange={props.onSeqAssemblyChange}
                        options={[
                          { value: "", label: "Not specified" },
                          { value: "GRCh38", label: "GRCh38", hint: "hg38" },
                          { value: "GRCh37", label: "GRCh37", hint: "hg19" },
                        ]}
                      />
                    </div>
                  </div>

                  {props.mode === "combined" && (
                    <div className="grid gap-4 border-t border-line-subtle pt-4 sm:grid-cols-3">
                      <div className="space-y-1.5">
                        <label htmlFor="seq-chr" className="block text-xs font-medium text-ink-secondary">
                          Snippet chromosome
                        </label>
                        <input
                          id="seq-chr"
                          placeholder="e.g. 17"
                          value={props.seqChromosome}
                          onChange={(e) => props.onSeqChromosomeChange(e.target.value)}
                          className="bm-input font-mono"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="seq-start" className="block text-xs font-medium text-ink-secondary">
                          Starting position
                        </label>
                        <input
                          id="seq-start"
                          placeholder="e.g. 100"
                          inputMode="numeric"
                          value={props.seqStartPos}
                          onChange={(e) => props.onSeqStartPosChange(e.target.value)}
                          className="bm-input bm-tabular font-mono"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="seq-strand" className="block text-xs font-medium text-ink-secondary">
                          Strand orientation
                        </label>
                        <ThemeSelect
                          id="seq-strand"
                          value={props.seqStrand}
                          onChange={(v) => props.onSeqStrandChange(v as "" | "+" | "-")}
                          options={[
                            { value: "", label: "Strand unknown" },
                            { value: "+", label: "Forward (+)" },
                            { value: "-", label: "Reverse (−)" },
                          ]}
                        />
                      </div>
                    </div>
                  )}
                </fieldset>
              )}

              {needsVariant && (
                <fieldset className="space-y-4 rounded-xl border border-line bg-surface-subtle/50 p-5">
                  <legend className="rounded-md border border-line bg-surface px-2.5 py-0.5 font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-brand-ink">
                    Genetic Change (Variant)
                  </legend>
                  <div className="flex flex-wrap gap-3">
                    {VARIANT_FORMATS.map((fmt) => {
                      const active = props.variantFormat === fmt.id;
                      return (
                        <label
                          key={fmt.id}
                          className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium transition ${
                            active
                              ? "border-brand bg-brand-soft text-brand-ink"
                              : "border-line bg-surface text-ink-secondary hover:border-line-input-hover"
                          }`}
                        >
                          <input
                            type="radio"
                            name="variant_format"
                            value={fmt.id}
                            checked={active}
                            onChange={() => {
                              props.onVariantFormatChange(fmt.id);
                              props.onClearAllErrors();
                            }}
                            className="accent-brand"
                          />
                          <span>{fmt.label}</span>
                        </label>
                      );
                    })}
                  </div>

                  {props.variantFormat === "rsid" && (
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <label htmlFor="rsid-input" className="block text-sm font-medium text-ink">
                          rsID <span aria-hidden="true" className="text-danger">*</span>
                        </label>
                        <input
                          id="rsid-input"
                          value={props.rsid}
                          onChange={(e) => {
                            props.onRsidChange(e.target.value);
                            props.onClearError("rsid");
                          }}
                          aria-invalid={Boolean(props.errors.rsid)}
                          placeholder="rs121912651"
                          spellCheck={false}
                          className="bm-input bm-tabular font-mono"
                        />
                        {props.errors.rsid && (
                          <p className="text-xs font-medium text-danger">Error: {props.errors.rsid}</p>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="rsid-assembly" className="block text-sm font-medium text-ink">
                          Genome map version (optional)
                        </label>
                        <ThemeSelect
                          id="rsid-assembly"
                          value={props.varAssembly}
                          onChange={props.onVarAssemblyChange}
                          options={[
                            { value: "", label: "Not specified" },
                            { value: "GRCh38", label: "GRCh38", hint: "hg38" },
                            { value: "GRCh37", label: "GRCh37", hint: "hg19" },
                          ]}
                        />
                      </div>
                    </div>
                  )}

                  {props.variantFormat === "hgvs" && (
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <label htmlFor="hgvs-input" className="block text-sm font-medium text-ink">
                          HGVS text <span aria-hidden="true" className="text-danger">*</span>
                        </label>
                        <input
                          id="hgvs-input"
                          value={props.hgvs}
                          onChange={(e) => {
                            props.onHgvsChange(e.target.value);
                            props.onClearError("hgvs");
                          }}
                          aria-invalid={Boolean(props.errors.hgvs)}
                          placeholder="NC_000017.11:g.7674220C>T"
                          spellCheck={false}
                          className="bm-input bm-tabular font-mono"
                        />
                        {props.errors.hgvs && (
                          <p className="text-xs font-medium text-danger">Error: {props.errors.hgvs}</p>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="hgvs-assembly" className="block text-sm font-medium text-ink">
                          Genome map version (optional)
                        </label>
                        <ThemeSelect
                          id="hgvs-assembly"
                          value={props.varAssembly}
                          onChange={props.onVarAssemblyChange}
                          options={[
                            { value: "", label: "Not specified" },
                            { value: "GRCh38", label: "GRCh38", hint: "hg38" },
                            { value: "GRCh37", label: "GRCh37", hint: "hg19" },
                          ]}
                        />
                      </div>
                    </div>
                  )}

                  {props.variantFormat === "genomic" && (
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="space-y-1.5">
                        <label htmlFor="var-org" className="block text-sm font-medium text-ink">
                          Species <span aria-hidden="true" className="text-danger">*</span>
                        </label>
                        <input
                          id="var-org"
                          value={props.varOrganism}
                          onChange={(e) => {
                            props.onVarOrganismChange(e.target.value);
                            props.onClearError("varOrganism");
                          }}
                          aria-invalid={Boolean(props.errors.varOrganism)}
                          className="bm-input"
                        />
                        {props.errors.varOrganism && (
                          <p className="text-xs font-medium text-danger">Error: {props.errors.varOrganism}</p>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="var-assembly" className="block text-sm font-medium text-ink">
                          Genome map version <span aria-hidden="true" className="text-danger">*</span>
                        </label>
                        <ThemeSelect
                          id="var-assembly"
                          value={props.varAssembly}
                          ariaInvalid={Boolean(props.errors.varAssembly)}
                          onChange={(v) => {
                            props.onVarAssemblyChange(v);
                            props.onClearError("varAssembly");
                          }}
                          placeholder="Choose version…"
                          options={[
                            { value: "", label: "Choose version…" },
                            { value: "GRCh38", label: "GRCh38", hint: "hg38 (recommended)" },
                            { value: "GRCh37", label: "GRCh37", hint: "hg19" },
                          ]}
                        />
                        {props.errors.varAssembly && (
                          <p className="text-xs font-medium text-danger">Error: {props.errors.varAssembly}</p>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="chr-input" className="block text-sm font-medium text-ink">
                          Chromosome <span aria-hidden="true" className="text-danger">*</span>
                        </label>
                        <input
                          id="chr-input"
                          value={props.chromosome}
                          onChange={(e) => {
                            props.onChromosomeChange(e.target.value);
                            props.onClearError("chromosome");
                          }}
                          aria-invalid={Boolean(props.errors.chromosome)}
                          placeholder="17"
                          className="bm-input font-mono"
                        />
                        {props.errors.chromosome && (
                          <p className="text-xs font-medium text-danger">Error: {props.errors.chromosome}</p>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="pos-input" className="block text-sm font-medium text-ink">
                          Position (starts at 1) <span aria-hidden="true" className="text-danger">*</span>
                        </label>
                        <input
                          id="pos-input"
                          inputMode="numeric"
                          value={props.position}
                          onChange={(e) => {
                            props.onPositionChange(e.target.value);
                            props.onClearError("position");
                          }}
                          aria-invalid={Boolean(props.errors.position)}
                          placeholder="7674220"
                          className="bm-input bm-tabular font-mono"
                        />
                        {props.errors.position && (
                          <p className="text-xs font-medium text-danger">Error: {props.errors.position}</p>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="ref-input" className="block text-sm font-medium text-ink">
                          Original letter(s) <span aria-hidden="true" className="text-danger">*</span>
                        </label>
                        <input
                          id="ref-input"
                          value={props.refAllele}
                          onChange={(e) => {
                            props.onRefAlleleChange(e.target.value);
                            props.onClearError("refAllele");
                          }}
                          aria-invalid={Boolean(props.errors.refAllele)}
                          placeholder="C"
                          className="bm-input bm-dna-field"
                        />
                        {props.errors.refAllele && (
                          <p className="text-xs font-medium text-danger">Error: {props.errors.refAllele}</p>
                        )}
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="alt-input" className="block text-sm font-medium text-ink">
                          New letter(s) <span aria-hidden="true" className="text-danger">*</span>
                        </label>
                        <input
                          id="alt-input"
                          value={props.altAllele}
                          onChange={(e) => {
                            props.onAltAlleleChange(e.target.value);
                            props.onClearError("altAllele");
                          }}
                          aria-invalid={Boolean(props.errors.altAllele)}
                          placeholder="T"
                          className="bm-input bm-dna-field"
                        />
                        {props.errors.altAllele && (
                          <p className="text-xs font-medium text-danger">Error: {props.errors.altAllele}</p>
                        )}
                      </div>
                    </div>
                  )}
                </fieldset>
              )}

              <div className="space-y-1.5">
                <label htmlFor="question-input" className="block text-sm font-medium text-ink">
                  Research question <span aria-hidden="true" className="text-danger">*</span>
                </label>
                <textarea
                  id="question-input"
                  rows={2}
                  value={props.question}
                  onChange={(e) => {
                    props.onQuestionChange(e.target.value);
                    props.onClearError("question");
                  }}
                  aria-invalid={Boolean(props.errors.question)}
                  placeholder="What evidence exists in published studies for this sequence or change?"
                  className="bm-input"
                />
                {props.errors.question && (
                  <p className="text-xs font-medium text-danger">Error: {props.errors.question}</p>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-subtle pt-4">
                <span className="text-xs text-ink-muted">
                  BioMind never silently assumes <span className="font-mono text-ink-secondary">GRCh37</span> or{" "}
                  <span className="font-mono text-ink-secondary">GRCh38</span>.
                </span>
                <button
                  type="submit"
                  disabled={props.submitting}
                  className="bm-btn-primary min-h-11 cursor-pointer rounded-xl px-6 py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {props.submitting ? "Submitting job…" : "Run Research Analysis"}
                </button>
              </div>
            </form>
          </div>
        </section>

        {/* Right Live Telemetry & Pipeline Rail */}
        <aside className="no-print space-y-5 xl:col-span-4">
          {isCompare && (
            <div className="bm-card rounded-2xl p-5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
                  Comparison Telemetry
                </h3>
                <span className="rounded-md bg-surface-muted px-2 py-0.5 font-mono text-[0.65rem] text-ink-secondary">
                  {(compareTelemetry.count * (compareTelemetry.count - 1)) / 2} pair{(compareTelemetry.count * (compareTelemetry.count - 1)) / 2 === 1 ? "" : "s"}
                </span>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3">
                <div className="rounded-xl border border-line-subtle bg-surface-subtle p-3">
                  <div className="font-mono text-[0.62rem] uppercase text-ink-muted">Sequences</div>
                  <div className="bm-display bm-tabular mt-0.5 text-xl font-bold text-ink">
                    {compareTelemetry.filled}/{compareTelemetry.count}
                  </div>
                </div>
                <div className="rounded-xl border border-line-subtle bg-surface-subtle p-3">
                  <div className="font-mono text-[0.62rem] uppercase text-ink-muted">Total DNA</div>
                  <div className="bm-display bm-tabular mt-0.5 text-xl font-bold text-brand-ink">
                    {compareTelemetry.totalBp.toLocaleString()} <span className="text-xs font-normal text-ink-muted">bp</span>
                  </div>
                </div>
              </div>
              <p className="mt-3 text-xs leading-relaxed text-ink-muted">
                {compareTelemetry.invalidCount > 0
                  ? `${compareTelemetry.invalidCount} sequence(s) contain invalid characters (only A, C, G, T, N allowed).`
                  : compareTelemetry.filled >= 2
                    ? compareTelemetry.equalLen
                      ? "All entered sequences have equal length — column-by-column conservation will be computed."
                      : "Lengths differ — global Needleman–Wunsch alignment (or k-mer fallback for very long inputs) will be used."
                    : "Enter at least 2 valid DNA sequences to compute exact matches, alignments, and differences."}
              </p>
            </div>
          )}

          {/* Live Sequence Inspector */}
          {needsSequence && (
            <div className="bm-card rounded-2xl p-5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
                  Live Sequence Telemetry
                </h3>
                <span className="rounded-md bg-surface-muted px-2 py-0.5 font-mono text-[0.65rem] text-ink-secondary">
                  {seqStats.isFasta ? "FASTA" : "RAW"}
                </span>
              </div>

              {seqStats.total === 0 ? (
                <p className="mt-3 text-xs leading-relaxed text-ink-muted">
                  Paste DNA letters or load a FASTA file to inspect base length, GC%, ambiguous
                  bases, and character validity before submitting.
                </p>
              ) : (
                <div className="mt-4 space-y-4">
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-xl border border-line-subtle bg-surface-subtle p-3">
                      <div className="font-mono text-[0.62rem] uppercase text-ink-muted">Length</div>
                      <div className="bm-display bm-tabular mt-0.5 text-xl font-bold text-ink">
                        {seqStats.total.toLocaleString()} <span className="text-xs font-normal text-ink-muted">bp</span>
                      </div>
                    </div>
                    <div className="rounded-xl border border-line-subtle bg-surface-subtle p-3">
                      <div className="font-mono text-[0.62rem] uppercase text-ink-muted">GC Content</div>
                      <div className="bm-display bm-tabular mt-0.5 text-xl font-bold text-brand-ink">
                        {seqStats.gcPct.toFixed(1)}%
                      </div>
                    </div>
                  </div>

                  {/* Base composition bar */}
                  <div className="space-y-1.5">
                    <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-surface-muted">
                      {[
                        { count: seqStats.a, color: "var(--bm-nt-a)" },
                        { count: seqStats.t, color: "var(--bm-nt-t)" },
                        { count: seqStats.c, color: "var(--bm-nt-c)" },
                        { count: seqStats.g, color: "var(--bm-nt-g)" },
                      ].map((seg, i) => (
                        <div
                          key={i}
                          style={{
                            width: `${seqStats.total > 0 ? (seg.count / seqStats.total) * 100 : 0}%`,
                            backgroundColor: seg.color,
                          }}
                        />
                      ))}
                    </div>
                    <div className="bm-tabular grid grid-cols-4 gap-1 font-mono text-[0.68rem]">
                      <span className="text-nt-a">A: {seqStats.a}</span>
                      <span className="text-nt-t">T: {seqStats.t}</span>
                      <span className="text-nt-c">C: {seqStats.c}</span>
                      <span className="text-nt-g">G: {seqStats.g}</span>
                    </div>
                  </div>

                  {seqStats.headerPreview && (
                    <div className="truncate rounded-lg border border-line-subtle bg-surface-subtle px-2.5 py-1.5 font-mono text-[0.68rem] text-ink-secondary">
                      &gt;{seqStats.headerPreview}
                    </div>
                  )}

                  {/* Color-coded mini nucleotide ribbon */}
                  <div className="overflow-hidden rounded-lg border border-line-subtle bg-surface-subtle px-2.5 py-2 font-mono text-[0.7rem] tracking-[0.09em]">
                    {seqStats.sampleStrip.split("").map((ch, idx) => (
                      <span
                        key={idx}
                        style={{
                          color:
                            ch === "A"
                              ? "var(--bm-nt-a)"
                              : ch === "T"
                                ? "var(--bm-nt-t)"
                                : ch === "C"
                                  ? "var(--bm-nt-c)"
                                  : ch === "G"
                                    ? "var(--bm-nt-g)"
                                    : ch === "N"
                                      ? "var(--bm-ink-muted)"
                                      : "var(--bm-danger)",
                        }}
                      >
                        {ch}
                      </span>
                    ))}
                    {seqStats.total > 64 && <span className="text-ink-muted">…</span>}
                  </div>

                  {(seqStats.n > 0 || seqStats.invalid > 0) && (
                    <div className="space-y-1 text-xs">
                      {seqStats.n > 0 && (
                        <p className="text-warning">
                          ⚠ Contains <span className="bm-tabular font-mono">{seqStats.n}</span> ambiguous <span className="font-mono">N</span> base(s).
                        </p>
                      )}
                      {seqStats.invalid > 0 && (
                        <p className="text-danger">
                          ! Contains <span className="bm-tabular font-mono">{seqStats.invalid}</span> non-DNA character(s).
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Active Pipeline Status Card */}
          <div className="bm-card rounded-2xl p-5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-brand-ink">
                Pipeline Monitor
              </h3>
              {jobActive && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-brand-soft-border bg-brand-soft px-2 py-0.5 font-mono text-[0.62rem] font-semibold uppercase text-brand-ink">
                  <span className="bm-live-dot size-1.5 rounded-full bg-brand" aria-hidden="true" />
                  Live
                </span>
              )}
            </div>

            {!props.jobStatus ? (
              <div className="mt-3 space-y-2.5 text-xs text-ink-muted">
                <p>No active job yet. Submit a run to stream execution stages in real time.</p>
                <div className="rounded-xl border border-line-subtle bg-surface-subtle p-3 font-mono text-[0.68rem] leading-relaxed text-ink-secondary">
                  1. Validate input &amp; assembly<br />
                  2. Annotate DB &amp; run DNABERT-2<br />
                  3. Detect ABO / RhD blood group<br />
                  4. Hybrid pgvector + FTS + RRF<br />
                  5. Rerank &amp; Qwen3 synthesis
                </div>
              </div>
            ) : (
              <div className="mt-3 space-y-3">
                {jobActive && (
                  <div className="relative h-24 overflow-hidden rounded-xl border border-line bg-[#07080B]">
                    <img
                      src="/dna-studio.jpg"
                      alt=""
                      aria-hidden="true"
                      className="bm-ambient-drift pointer-events-none h-full w-full object-cover opacity-80"
                    />
                    <div
                      aria-hidden="true"
                      className="bm-caustic-sweep pointer-events-none absolute inset-y-0 left-0 w-1/3"
                      style={{
                        background:
                          "linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.28) 50%, transparent 100%)",
                      }}
                    />
                  </div>
                )}

                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="bm-tabular truncate rounded bg-surface-muted px-2 py-0.5 font-mono text-ink-secondary">
                    {props.jobStatus.research_id}
                  </span>
                  <strong className="font-mono text-[0.68rem] uppercase text-brand-ink">
                    {props.jobStatus.status}
                  </strong>
                </div>

                {props.events.length > 0 && (
                  <ol className="max-h-56 space-y-2 overflow-y-auto border-l-2 border-brand-soft-border pl-3 text-xs text-ink-secondary">
                    {props.events.map((ev, idx) => (
                      <li key={`${idx}-${ev.created_at}`}>
                        <span className="font-semibold capitalize text-ink">{ev.event_type}</span>
                        {ev.stage && (
                          <span className="font-mono text-[0.65rem] text-ink-muted"> ({ev.stage})</span>
                        )}
                        <div className="text-ink-muted">{ev.message}</div>
                      </li>
                    ))}
                  </ol>
                )}

                {jobActive && (
                  <button
                    type="button"
                    onClick={props.onCancelJob}
                    className="bm-btn-secondary w-full cursor-pointer rounded-xl py-2 text-xs font-medium hover:border-danger-border hover:bg-danger-soft hover:text-danger"
                  >
                    Cancel job
                  </button>
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      {/* Inline Report Preview */}
      {props.report && (
        <div className="space-y-3">
          <div className="no-print flex justify-end">
            <button
              type="button"
              onClick={props.onOpenFullReport}
              className="bm-btn-secondary cursor-pointer rounded-xl px-4 py-2 text-xs font-medium"
            >
              Open full dossier view →
            </button>
          </div>
          <Suspense fallback={<div className="bm-card rounded-2xl p-6"><DnaCardLoader label="Rendering dossier…" /></div>}>
            <ReportView envelope={props.report} />
          </Suspense>
        </div>
      )}
    </div>
  );
}
