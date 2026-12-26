import { useEffect, useMemo, useRef, useState } from "react";
import {
  deleteKnowledgeDocument,
  fetchIngestJobStatus,
  fetchKnowledgeDocuments,
  uploadKnowledgeDocument,
  type KnowledgeDoc,
  type ProjectSummary,
} from "../api";

interface KnowledgeBasePanelProps {
  projects: ProjectSummary[];
  onDocsChange?: (docs: KnowledgeDoc[]) => void;
}

export function KnowledgeBasePanel({ projects, onDocsChange }: KnowledgeBasePanelProps) {
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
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
  const fileInputRef = useRef<HTMLInputElement | null>(null);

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
    try {
      const next = await fetchKnowledgeDocuments();
      setDocs(next);
      onDocsChange?.(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load documents.");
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
      const pid = targetProjectId ? Number(targetProjectId) : null;
      const accepted = await uploadKnowledgeDocument(selectedFile, pid);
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
      <section className="bm-card-glow overflow-hidden rounded-2xl">
        <div className="bm-accent-rule w-full" aria-hidden="true" />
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
          {jobMessage && (
            <div
              role="status"
              className="mt-4 flex items-center gap-2 rounded-xl border border-bio-border bg-bio-soft p-3 text-sm text-bio-ink"
            >
              <span aria-hidden="true" className={activeJobId ? "bm-live-dot" : ""}>●</span>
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
                <select
                  id="kb-scope"
                  value={targetProjectId}
                  onChange={(e) => setTargetProjectId(e.target.value)}
                  className="bm-input w-auto py-2 text-xs"
                >
                  <option value="">Personal (only me)</option>
                  {editableProjects.map((p) => (
                    <option key={p.id} value={String(p.id)}>
                      Project: {p.name}
                    </option>
                  ))}
                </select>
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
              className="bm-input w-48 py-1.5 text-xs"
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

        {filteredDocs.length === 0 ? (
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
                        {doc.is_shared_sample
                          ? "Shared starter"
                          : doc.project_name
                            ? `Project: ${doc.project_name}`
                            : "Personal"}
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
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(doc.id)}
                            className="cursor-pointer rounded-md border border-line px-2.5 py-1 text-[0.7rem] font-medium text-ink-muted transition hover:border-danger-border hover:bg-danger-soft hover:text-danger"
                          >
                            Delete
                          </button>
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
    </div>
  );
}
