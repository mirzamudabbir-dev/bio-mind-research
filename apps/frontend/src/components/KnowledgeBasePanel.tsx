import { useEffect, useState } from "react";
import {
  fetchIngestJobStatus,
  fetchKnowledgeDocuments,
  uploadKnowledgeDocument,
  type KnowledgeDoc,
  type ProjectSummary,
} from "../api";

interface KnowledgeBasePanelProps {
  projects: ProjectSummary[];
}

export function KnowledgeBasePanel({ projects }: KnowledgeBasePanelProps) {
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [targetProjectId, setTargetProjectId] = useState<string>("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [jobMessage, setJobMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const editableProjects = projects.filter((p) => p.role === "owner" || p.role === "editor");

  const loadDocs = async () => {
    try {
      setDocs(await fetchKnowledgeDocuments());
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
      setJobMessage(`Uploaded ${accepted.filename} to R2. Waiting for the worker to index it…`);
      setSelectedFile(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="bm-card rounded-2xl p-6">
        <p className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
          Literature Corpus
        </p>
        <h2 className="mt-1 text-lg font-semibold tracking-tight text-ink">
          Upload Papers to Knowledge Base
        </h2>
        <p className="mt-1.5 max-w-[68ch] text-sm text-ink-secondary">
          Add <strong className="font-mono text-xs text-ink">.pdf</strong>,{" "}
          <strong className="font-mono text-xs text-ink">.xml</strong>,{" "}
          <strong className="font-mono text-xs text-ink">.txt</strong>, or{" "}
          <strong className="font-mono text-xs text-ink">.md</strong> files (up to 20 MB). Files are
          stored privately in Cloudflare R2 and indexed automatically in the background by your Python
          worker.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger"
          >
            <span aria-hidden="true" className="font-semibold">
              !
            </span>
            <span>{error}</span>
          </div>
        )}
        {jobMessage && (
          <div
            role="status"
            className="mt-4 flex items-start gap-2 rounded-lg border border-bio-border bg-bio-soft p-3 text-sm text-bio-ink"
          >
            <span aria-hidden="true" className="font-semibold">
              ●
            </span>
            <span>{jobMessage}</span>
          </div>
        )}

        <form onSubmit={handleUpload} className="mt-5 grid gap-3 sm:grid-cols-3">
          <input
            type="file"
            accept=".pdf,.xml,.txt,.md"
            onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
            className="text-xs text-ink-secondary file:mr-3 file:px-3 file:py-2 file:text-xs"
          />
          <select
            value={targetProjectId}
            onChange={(e) => setTargetProjectId(e.target.value)}
            className="rounded-lg border border-line-input bg-surface px-3 py-2 text-sm text-ink transition hover:border-line-input-hover"
          >
            <option value="">Personal (only me)</option>
            {editableProjects.map((p) => (
              <option key={p.id} value={String(p.id)}>
                Project: {p.name}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={uploading}
            className="bm-btn-primary rounded-lg px-4 py-2 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
          >
            {uploading ? "Uploading…" : "Upload & Index"}
          </button>
        </form>
      </section>

      <section className="bm-card rounded-2xl p-6">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-semibold tracking-tight text-ink">
              Available Documents
            </h3>
            <p className="bm-tabular mt-0.5 font-mono text-xs text-ink-muted">
              {docs.length} indexed source{docs.length === 1 ? "" : "s"}
            </p>
          </div>
          <button
            type="button"
            onClick={loadDocs}
            className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
          >
            Refresh
          </button>
        </div>
        {docs.length === 0 ? (
          <p className="mt-4 rounded-xl border border-dashed border-line p-5 text-sm text-ink-muted">
            No documents available yet.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-line bg-surface-subtle text-[0.7rem] font-semibold uppercase tracking-[0.08em] text-ink-muted">
                  <th className="py-2.5 pl-3 pr-4">File</th>
                  <th className="py-2.5 pr-4">Scope</th>
                  <th className="py-2.5 pr-4">Type</th>
                  <th className="py-2.5 pr-4 text-right">Chunks</th>
                  <th className="py-2.5 pl-4 pr-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle text-ink-secondary">
                {docs.map((doc) => (
                  <tr key={doc.id} className="transition-colors hover:bg-surface-subtle/70">
                    <td className="py-3 pl-3 pr-4 font-medium text-ink">{doc.source_key}</td>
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
                      <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-subtle px-2.5 py-0.5 text-xs font-medium capitalize text-ink-secondary">
                        <span
                          aria-hidden="true"
                          className={`size-1.5 rounded-full ${
                            doc.ingestion_status === "completed" ||
                            doc.ingestion_status === "indexed"
                              ? "bg-bio"
                              : doc.ingestion_status === "failed"
                                ? "bg-danger"
                                : "bg-warning"
                          }`}
                        />
                        {doc.ingestion_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
