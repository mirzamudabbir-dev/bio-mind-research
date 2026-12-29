import { useEffect, useMemo, useRef, useState } from "react";
import { DnaCardLoader } from "./DnaCardLoader";
import { ThemeSelect } from "./ThemeSelect";
import {
  deleteKnowledgeDocument,
  fetchIngestJobStatus,
  fetchKnowledgeDocuments,
  importEuropePmcPaper,
  searchEuropePmc,
  searchKnowledgeBase,
  updateDocumentAccess,
  uploadKnowledgeDocument,
  type DocumentAccessScope,
  type EuropePmcHit,
  type KnowledgeDoc,
  type LiteraturePassage,
  type ProjectSummary,
} from "../api";

interface KnowledgeBasePanelProps {
  projects: ProjectSummary[];
  onDocsChange?: (docs: KnowledgeDoc[]) => void;
}

export function KnowledgeBasePanel({ projects, onDocsChange }: KnowledgeBasePanelProps) {
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [docsLoading, setDocsLoading] = useState(true);
  const [targetProjectId, setTargetProjectId] = useState<string>("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [search, setSearch] = useState("");
  const [uploading, setUploading] = useState(false);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [jobMessage, setJobMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [editingDoc, setEditingDoc] = useState<KnowledgeDoc | null>(null);
  const [editScope, setEditScope] = useState<DocumentAccessScope>("personal");
  const [editProjectIds, setEditProjectIds] = useState<number[]>([]);
  const [savingAccess, setSavingAccess] = useState(false);

  const parseUploadScope = (): { projectId: number | null; accessScope: DocumentAccessScope } => {
    if (targetProjectId === "shared_all") return { projectId: null, accessScope: "shared_all" };
    if (targetProjectId) return { projectId: Number(targetProjectId), accessScope: "projects" };
    return { projectId: null, accessScope: "personal" };
  };

  const openAccessModal = (doc: KnowledgeDoc) => {
    const scope: DocumentAccessScope =
      doc.access_scope ?? (doc.project_id ? "projects" : "personal");
    setEditScope(scope);
    setEditProjectIds(
      doc.shared_project_ids && doc.shared_project_ids.length > 0
        ? [...doc.shared_project_ids]
        : doc.project_id
          ? [doc.project_id]
          : [],
    );
    setError(null);
    setEditingDoc(doc);
  };

  const toggleEditProject = (pid: number) => {
    setEditProjectIds((prev) =>
      prev.includes(pid) ? prev.filter((x) => x !== pid) : [...prev, pid],
    );
  };

  const handleSaveAccess = async () => {
    if (!editingDoc) return;
    if (editScope === "projects" && editProjectIds.length === 0) {
      setError("Select at least one project or switch to Personal / All projects.");
      return;
    }
    setError(null);
    setSavingAccess(true);
    try {
      await updateDocumentAccess(
        editingDoc.id,
        editScope,
        editScope === "projects" ? editProjectIds : [],
      );
      setJobMessage(
        editScope === "personal"
          ? `"${editingDoc.source_key}" is now Personal only.`
          : editScope === "shared_all"
            ? `"${editingDoc.source_key}" is now available to all projects and personal.`
            : `"${editingDoc.source_key}" access updated for ${editProjectIds.length} project(s).`,
      );
      setEditingDoc(null);
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update document access.");
    } finally {
      setSavingAccess(false);
    }
  };
  const [kbQuery, setKbQuery] = useState("");
  const [kbSearching, setKbSearching] = useState(false);
  const [kbResults, setKbResults] = useState<LiteraturePassage[] | null>(null);
  const [kbDurationMs, setKbDurationMs] = useState<number | null>(null);
  const [epmcInput, setEpmcInput] = useState("");
  const [epmcBusy, setEpmcBusy] = useState(false);
  const [epmcHits, setEpmcHits] = useState<EuropePmcHit[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleKbSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!kbQuery.trim()) return;
    setError(null);
    setKbSearching(true);
    try {
      const pid =
        targetProjectId && targetProjectId !== "shared_all" ? Number(targetProjectId) : null;
      const res = await searchKnowledgeBase(kbQuery.trim(), 5, pid);
      setKbResults(res.passages ?? []);
      setKbDurationMs(res.duration_ms);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setKbSearching(false);
    }
  };

  const handleEpmcImport = async (identifier: string) => {
    setError(null);
    setJobMessage(null);
    setEpmcBusy(true);
    try {
      const { projectId: pid, accessScope } = parseUploadScope();
      const accepted = await importEuropePmcPaper(identifier, pid, accessScope);
      setActiveJobId(accepted.job_id);
      setJobMessage(
        `Imported ${accepted.filename} (${accepted.content_mode === "fulltext_xml" ? "full-text XML" : "abstract XML"}) to R2. Indexing…`,
      );
      setEpmcInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not import paper.");
    } finally {
      setEpmcBusy(false);
    }
  };

  const handleEpmcSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = epmcInput.trim();
    if (!raw) return;
    if (/^(pmid:\s*)?\d+$|^pmc\d+$|^(doi:\s*)?10\.\d{4,9}\//i.test(raw)) {
      await handleEpmcImport(raw);
      return;
    }
    setError(null);
    setEpmcBusy(true);
    try {
      setEpmcHits(await searchEuropePmc(raw, 6));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Europe PMC search failed.");
    } finally {
      setEpmcBusy(false);
    }
  };

  const handleDeleteDoc = async (doc: KnowledgeDoc) => {
    setError(null);
    setJobMessage(null);
    setDeletingId(doc.id);
    try {
      await deleteKnowledgeDocument(doc.id);
      setConfirmDeleteId(null);
      setJobMessage(`Deleted "${doc.source_key}" from Knowledge Base and Cloudflare R2.`);
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete document.");
    } finally {
      setDeletingId(null);
    }
  };

  const editableProjects = projects.filter((p) => p.role === "owner" || p.role === "editor");

  const loadDocs = async () => {
    setDocsLoading(true);
    try {
      const next = await fetchKnowledgeDocuments();
      setDocs(next);
      onDocsChange?.(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load documents.");
    } finally {
      setDocsLoading(false);
    }
  };

  useEffect(() => {
    loadDocs();
  }, []);

  useEffect(() => {
    if (!activeJobId) return;
    let stopped = false;
    const poll = async () => {
      try {
        const info = await fetchIngestJobStatus(activeJobId);
        if (stopped) return;
        setJobMessage(`Indexing ${info.filename ?? "file"}: ${info.status}`);
        if (info.status === "completed") {
          setJobMessage(`Done! ${info.filename ?? "File"} is now searchable in BioMind.`);
          stopped = true;
          setActiveJobId(null);
          await loadDocs();
        } else if (info.status === "failed" || info.status === "dlq") {
          setError(info.last_error || "Document indexing failed.");
          stopped = true;
          setActiveJobId(null);
        }
      } catch {
        // retry on next tick
      }
    };
    poll();
    const timer = window.setInterval(() => {
      if (!stopped) poll();
    }, 3000);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [activeJobId]);

  const validateAndPick = (file: File | null) => {
    setError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    if (!/\.(pdf|xml|txt|md)$/i.test(file.name)) {
      setError("Unsupported file type. Please choose a .pdf, .xml, .txt, or .md file.");
      return;
    }
    if (file.size > 20 * 1024 * 1024) {
      setError("File exceeds the 20 MB limit.");
      return;
    }
    setSelectedFile(file);
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setJobMessage(null);
    if (!selectedFile) {
      setError("Please pick a .pdf, .xml, .txt, or .md file first.");
      return;
    }
    setUploading(true);
    try {
      const { projectId: pid, accessScope } = parseUploadScope();
      const accepted = await uploadKnowledgeDocument(selectedFile, pid, accessScope);
      setActiveJobId(accepted.job_id);
      setJobMessage(`Uploaded ${accepted.filename} to R2. Waiting for worker indexing…`);
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const totalChunks = useMemo(() => docs.reduce((s, d) => s + (d.chunk_count || 0), 0), [docs]);
  const failedCount = useMemo(
    () => docs.filter((d) => d.ingestion_status === "failed").length,
    [docs],
  );
  const readyCount = useMemo(
    () =>
      docs.filter((d) => d.ingestion_status === "completed" || d.ingestion_status === "indexed")
        .length,
    [docs],
  );

  const filteredDocs = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return docs;
    return docs.filter(
      (d) =>
        d.source_key.toLowerCase().includes(q) ||
        (d.title ?? "").toLowerCase().includes(q) ||
        (d.project_name ?? "").toLowerCase().includes(q),
    );
  }, [docs, search]);

  return (
    <div className="bm-animate-in space-y-6">
      {/* KPI strip */}
      <div className="grid gap-4 sm:grid-cols-4">
        {[
          { label: "Total Sources", value: docs.length, accent: "bg-brand" },
          { label: "Searchable Ready", value: readyCount, accent: "bg-bio" },
          { label: "Total Chunks", value: totalChunks.toLocaleString(), accent: "bg-neural" },
          { label: "Failed", value: failedCount, accent: failedCount > 0 ? "bg-danger" : "bg-line-input" },
        ].map((kpi) => (
          <div key={kpi.label} className="bm-card rounded-2xl p-4">
            <div className="flex items-center justify-between">
              <span className="font-mono text-[0.65rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                {kpi.label}
              </span>
              <span className={`size-2 rounded-full ${kpi.accent}`} aria-hidden="true" />
            </div>
            <div className="bm-display bm-tabular mt-1.5 text-2xl font-bold text-ink">{kpi.value}</div>
          </div>
        ))}
      </div>

      {/* Upload zone */}
      <div className="grid gap-4 lg:grid-cols-2">
        {/* Live Knowledge Base Search */}
        <section className="bm-card rounded-2xl p-5">
          <p className="font-mono text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-brand-ink">
            Hybrid Retrieval (pgvector + FTS + Reranker)
          </p>
          <h3 className="bm-display mt-0.5 text-lg font-bold text-ink">Search Knowledge Base</h3>
          <form onSubmit={handleKbSearch} className="mt-3 flex gap-2">
            <input
              type="text"
              value={kbQuery}
              onChange={(e) => setKbQuery(e.target.value)}
              placeholder="Ask a question across your papers…"
              className="bm-input flex-1 text-sm"
            />
            <button
              type="submit"
              disabled={kbSearching}
              className="bm-btn-primary cursor-pointer rounded-xl px-4 py-2 text-xs font-semibold disabled:opacity-60"
            >
              {kbSearching ? "Searching…" : "Search"}
            </button>
          </form>
          {kbSearching ? (
            <DnaCardLoader
              label="Searching hybrid corpus…"
              sublabel="pgvector + FTS + BGE reranker"
              className="mt-3"
            />
          ) : kbResults !== null && (
            <div className="mt-3 space-y-2">
              <p className="font-mono text-[0.66rem] text-ink-muted">
                {kbResults.length} passage(s){kbDurationMs !== null ? ` · ${(kbDurationMs / 1000).toFixed(2)}s` : ""}
              </p>
              {kbResults.length === 0 ? (
                <p className="text-xs text-ink-muted">No matching passages found.</p>
              ) : (
                <ul className="max-h-60 space-y-2 overflow-y-auto pr-1">
                  {kbResults.map((p, i) => (
                    <li key={`${p.chunk_id}-${i}`} className="rounded-xl border border-line-subtle bg-surface-subtle p-3 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-1 font-mono text-[0.65rem] text-ink-muted">
                        <span className="font-semibold text-ink">{p.source_key}{p.page_start ? ` · p.${p.page_start}` : ""}</span>
                        <span>
                          RRF {p.rrf_score.toFixed(4)}
                          {p.rerank_score !== null ? ` · Rerank ${p.rerank_score.toFixed(2)}` : ""}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-3 text-ink-secondary">{p.text}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </section>

        {/* Direct Europe PMC / PubMed Importer */}
        <section className="bm-card rounded-2xl p-5">
          <p className="font-mono text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
            Europe PMC / PubMed
          </p>
          <h3 className="bm-display mt-0.5 text-lg font-bold text-ink">Import Open-Access Paper</h3>
          <form onSubmit={handleEpmcSubmit} className="mt-3 flex gap-2">
            <input
              type="text"
              value={epmcInput}
              onChange={(e) => setEpmcInput(e.target.value)}
              placeholder="Paste PMID, PMCID, DOI, or search topic…"
              className="bm-input flex-1 text-sm"
            />
            <button
              type="submit"
              disabled={epmcBusy}
              className="bm-btn-secondary cursor-pointer rounded-xl px-4 py-2 text-xs font-semibold disabled:opacity-60"
            >
              {epmcBusy ? "Working…" : "Find / Import"}
            </button>
          </form>
          {epmcBusy ? (
            <DnaCardLoader
              label="Querying Europe PMC…"
              sublabel="Retrieving open-access literature"
              className="mt-3"
            />
          ) : epmcHits.length > 0 && (
            <ul className="mt-3 max-h-60 space-y-2 overflow-y-auto pr-1">
              {epmcHits.map((h, idx) => {
                const idToImport = h.pmcid || h.pmid || h.doi || "";
                return (
                  <li key={`${idToImport}-${idx}`} className="flex items-start justify-between gap-2 rounded-xl border border-line-subtle bg-surface-subtle p-3 text-xs">
                    <div className="min-w-0">
                      <p className="font-medium text-ink">{h.title}</p>
                      <p className="mt-0.5 font-mono text-[0.65rem] text-ink-muted">
                        {[h.pmcid, h.pmid ? `PMID:${h.pmid}` : null, h.pub_year].filter(Boolean).join(" · ")}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={epmcBusy || !idToImport}
                      onClick={() => handleEpmcImport(idToImport)}
                      className="bm-btn-primary shrink-0 cursor-pointer rounded-lg px-2.5 py-1 text-[0.68rem] font-semibold disabled:opacity-60"
                    >
                      Import
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      {/* Upload zone */}
      <section className="bm-card-glow overflow-hidden rounded-2xl">
        <div className="p-6">
          <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
            Literature Corpus
          </p>
          <h2 className="bm-display mt-0.5 text-xl font-bold tracking-tight text-ink">
            Upload Papers to Knowledge Base
          </h2>
          <p className="mt-1 max-w-[68ch] text-sm text-ink-secondary">
            Files are stored privately in Cloudflare R2 and indexed automatically into PostgreSQL
            (<span className="font-mono text-xs text-ink">pgvector + FTS</span>) by your Python worker.
          </p>

          {error && (
            <div
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-xl border border-danger-border bg-danger-soft p-3 text-sm text-danger"
            >
              <span aria-hidden="true" className="font-bold">!</span>
              <span>{error}</span>
            </div>
          )}
          {(uploading || activeJobId) ? (
            <div
              role="status"
              className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-bio-border bg-bio-soft px-3.5 py-2.5 text-sm text-bio-ink"
            >
              <DnaCardLoader
                variant="compact"
                label={uploading ? "Uploading paper to R2…" : jobMessage || "Indexing document…"}
              />
            </div>
          ) : jobMessage && (
            <div
              role="status"
              className="mt-4 flex items-center gap-2 rounded-xl border border-bio-border bg-bio-soft p-3 text-sm text-bio-ink"
            >
              <span aria-hidden="true">●</span>
              <span>{jobMessage}</span>
            </div>
          )}

          <form onSubmit={handleUpload} className="mt-5 space-y-4">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                validateAndPick(e.dataTransfer.files?.[0] ?? null);
              }}
              className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-7 text-center transition ${
                dragActive
                  ? "border-brand bg-brand-soft"
                  : "border-line bg-surface-subtle/50 hover:border-line-input-hover"
              }`}
            >
              <p className="text-sm font-medium text-ink">
                {selectedFile ? (
                  <>
                    Selected: <span className="font-mono text-brand-ink">{selectedFile.name}</span>{" "}
                    <span className="bm-tabular text-xs text-ink-muted">
                      ({(selectedFile.size / 1024 / 1024).toFixed(2)} MB)
                    </span>
                  </>
                ) : (
                  "Drag & drop a research paper here, or browse"
                )}
              </p>
              <p className="mt-1 font-mono text-[0.7rem] text-ink-muted">
                .PDF · .XML · .TXT · .MD — up to 20 MB
              </p>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.xml,.txt,.md"
                onChange={(e) => validateAndPick(e.target.files?.[0] ?? null)}
                className="mt-4 text-xs text-ink-secondary file:mr-3 file:px-3.5 file:py-2 file:text-xs"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <label htmlFor="kb-scope" className="text-xs font-medium text-ink-secondary">
                  Visibility:
                </label>
                <ThemeSelect
                  id="kb-scope"
                  compact
                  value={targetProjectId}
                  onChange={setTargetProjectId}
                  className="min-w-44"
                  options={[
                    { value: "shared_all", label: "All projects & personal", hint: "Shared across workspaces" },
                    { value: "", label: "Personal (only me)", hint: "Private corpus" },
                    ...editableProjects.map((p) => ({
                      value: String(p.id),
                      label: `Project: ${p.name}`,
                      hint: `${p.role} access`,
                    })),
                  ]}
                />
              </div>
              <button
                type="submit"
                disabled={uploading}
                className="bm-btn-primary cursor-pointer rounded-xl px-5 py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
              >
                {uploading ? "Uploading…" : "Upload & Index Paper"}
              </button>
            </div>
          </form>
        </div>
      </section>

      {/* Documents table */}
      <section className="bm-card rounded-2xl p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="bm-display text-base font-semibold tracking-tight text-ink">
              Indexed Documents
            </h3>
            <p className="bm-tabular font-mono text-xs text-ink-muted">
              {filteredDocs.length} of {docs.length} source{docs.length === 1 ? "" : "s"}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter files…"
              aria-label="Filter documents"
              className="bm-input w-full py-1.5 text-xs sm:w-52"
            />
            <button
              type="button"
              onClick={loadDocs}
              className="bm-btn-secondary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-medium"
            >
              Refresh
            </button>
          </div>
        </div>

        {docsLoading ? (
          <DnaCardLoader
            label="Loading indexed papers…"
            sublabel="Syncing knowledge corpus"
            className="mt-4"
          />
        ) : filteredDocs.length === 0 ? (
          <p className="mt-4 rounded-xl border border-dashed border-line p-6 text-center text-sm text-ink-muted">
            {docs.length === 0 ? "No documents available yet." : "No files match your filter."}
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-surface-subtle text-[0.68rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
                  <th className="py-2.5 pl-3 pr-4">File</th>
                  <th className="py-2.5 pr-4">Scope</th>
                  <th className="py-2.5 pr-4">Type</th>
                  <th className="py-2.5 pr-4 text-right">Chunks</th>
                  <th className="py-2.5 pl-4 pr-3">Status</th>
                  <th className="py-2.5 pl-3 pr-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle text-ink-secondary">
                {filteredDocs.map((doc) => {
                  const ok =
                    doc.ingestion_status === "completed" || doc.ingestion_status === "indexed";
                  const fail = doc.ingestion_status === "failed";
                  return (
                    <tr key={doc.id} className="transition-colors hover:bg-surface-subtle/70">
                      <td className="py-3 pl-3 pr-4">
                        <div className="font-medium text-ink">{doc.source_key}</div>
                        {doc.error_message && (
                          <div className="mt-0.5 text-xs text-danger">{doc.error_message}</div>
                        )}
                      </td>
                      <td className="py-3 pr-4 text-xs">
                        {doc.is_shared_sample ? (
                          <span className="inline-flex rounded-full border border-line bg-surface-muted px-2 py-0.5 font-mono text-[0.65rem] text-ink-secondary">
                            Shared starter
                          </span>
                        ) : doc.access_scope === "shared_all" ? (
                          <span className="inline-flex rounded-full border border-bio-border bg-bio-soft px-2 py-0.5 font-mono text-[0.65rem] font-medium text-bio-ink">
                            All projects &amp; personal
                          </span>
                        ) : doc.access_scope === "projects" || (doc.shared_projects && doc.shared_projects.length > 0) ? (
                          <span className="inline-flex flex-wrap gap-1">
                            {(doc.shared_projects && doc.shared_projects.length > 0
                              ? doc.shared_projects
                              : doc.project_name
                                ? [{ id: doc.project_id ?? 0, name: doc.project_name }]
                                : []
                            ).map((sp) => (
                              <span
                                key={sp.id}
                                className="inline-flex rounded-full border border-brand-soft-border bg-brand-soft px-2 py-0.5 font-mono text-[0.65rem] text-brand-ink"
                              >
                                {sp.name}
                              </span>
                            ))}
                          </span>
                        ) : (
                          <span className="inline-flex rounded-full border border-line bg-surface-subtle px-2 py-0.5 font-mono text-[0.65rem] text-ink-muted">
                            Personal only
                          </span>
                        )}
                      </td>
                      <td className="py-3 pr-4 font-mono text-xs uppercase text-ink-muted">
                        {doc.source_type}
                      </td>
                      <td className="bm-tabular py-3 pr-4 text-right font-mono text-xs text-ink">
                        {doc.chunk_count}
                      </td>
                      <td className="py-3 pl-4 pr-3">
                        <span
                          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[0.66rem] font-semibold capitalize ${
                            ok
                              ? "border-verified-border bg-verified-soft text-verified"
                              : fail
                                ? "border-danger-border bg-danger-soft text-danger"
                                : "border-warning-border bg-warning-soft text-warning"
                          }`}
                        >
                          <span aria-hidden="true">{ok ? "✓" : fail ? "!" : "●"}</span>
                          {doc.ingestion_status}
                        </span>
                      </td>
                      <td className="py-3 pl-3 pr-3 text-right">
                        {doc.is_shared_sample ? (
                          <span className="font-mono text-[0.66rem] text-ink-muted">Protected</span>
                        ) : confirmDeleteId === doc.id ? (
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={deletingId === doc.id}
                              onClick={() => handleDeleteDoc(doc)}
                              className="cursor-pointer rounded-md border border-danger-border bg-danger-soft px-2 py-0.5 text-[0.7rem] font-semibold text-danger disabled:opacity-60"
                            >
                              {deletingId === doc.id ? "Deleting…" : "Confirm"}
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              className="cursor-pointer rounded-md border border-line bg-surface px-2 py-0.5 text-[0.7rem] text-ink-muted hover:text-ink"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <div className="inline-flex items-center gap-1.5">
                            {doc.can_manage_access !== false && (
                              <button
                                type="button"
                                onClick={() => openAccessModal(doc)}
                                className="cursor-pointer rounded-md border border-line px-2.5 py-1 text-[0.7rem] font-medium text-ink-secondary transition hover:border-brand-soft-border hover:bg-brand-soft hover:text-brand-ink"
                              >
                                Access
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(doc.id)}
                              className="cursor-pointer rounded-md border border-line px-2.5 py-1 text-[0.7rem] font-medium text-ink-muted transition hover:border-danger-border hover:bg-danger-soft hover:text-danger"
                            >
                              Delete
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {editingDoc && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Manage document access"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
          onClick={() => !savingAccess && setEditingDoc(null)}
        >
          <div
            className="bm-card-glow w-full max-w-md rounded-2xl p-6"
            onClick={(e) => e.stopPropagation()}
          >
            <p className="font-mono text-[0.66rem] font-semibold uppercase tracking-[0.14em] text-bio-ink">
              Document Access Control
            </p>
            <h3 className="bm-display mt-1 truncate text-lg font-bold text-ink">
              {editingDoc.source_key}
            </h3>
            <p className="mt-1 text-xs text-ink-muted">
              Choose whether this document stays private, is shared with specific team projects, or is available across all projects and personal runs.
            </p>

            <div className="mt-4 space-y-2.5">
              {(
                [
                  {
                    id: "personal" as DocumentAccessScope,
                    title: "Personal only",
                    desc: "Visible only in your personal workspace.",
                  },
                  {
                    id: "projects" as DocumentAccessScope,
                    title: "Selected project(s)",
                    desc: "Share with one or more projects you edit or own.",
                  },
                  {
                    id: "shared_all" as DocumentAccessScope,
                    title: "All projects & personal",
                    desc: "Available across every project and personal research run.",
                  },
                ]
              ).map((opt) => {
                const active = editScope === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setEditScope(opt.id)}
                    className={`w-full cursor-pointer rounded-xl border p-3 text-left transition ${
                      active
                        ? "border-brand bg-brand-soft text-brand-ink ring-1 ring-brand"
                        : "border-line bg-surface-subtle text-ink-secondary hover:border-line-input-hover"
                    }`}
                  >
                    <div className="text-sm font-semibold">{opt.title}</div>
                    <div className="mt-0.5 text-xs text-ink-muted">{opt.desc}</div>
                  </button>
                );
              })}
            </div>

            {editScope === "projects" && (
              <div className="mt-4 rounded-xl border border-line bg-surface-subtle/60 p-3">
                <p className="mb-2 font-mono text-[0.65rem] font-semibold uppercase tracking-[0.1em] text-ink-muted">
                  Select projects
                </p>
                {editableProjects.length === 0 ? (
                  <p className="text-xs text-ink-muted">
                    You do not have owner/editor access to any projects yet.
                  </p>
                ) : (
                  <ul className="space-y-1.5">
                    {editableProjects.map((proj) => {
                      const checked = editProjectIds.includes(proj.id);
                      return (
                        <li key={proj.id}>
                          <label className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2 py-1.5 text-xs text-ink hover:bg-surface">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleEditProject(proj.id)}
                              className="size-4 accent-brand"
                            />
                            <span className="font-medium">{proj.name}</span>
                            <span className="ml-auto font-mono text-[0.65rem] text-ink-muted">
                              {proj.role}
                            </span>
                          </label>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            )}

            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                disabled={savingAccess}
                onClick={() => setEditingDoc(null)}
                className="bm-btn-secondary cursor-pointer rounded-xl px-4 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={savingAccess}
                onClick={handleSaveAccess}
                className="bm-btn-primary cursor-pointer rounded-xl px-4 py-2 text-xs font-semibold disabled:opacity-60"
              >
                {savingAccess ? "Saving…" : "Save access"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
