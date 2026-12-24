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
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-lg font-semibold text-slate-900">Upload Papers to Knowledge Base</h2>
        <p className="mt-1 text-sm text-slate-600">
          Add <strong>.pdf</strong>, <strong>.xml</strong>, <strong>.txt</strong>, or{" "}
          <strong>.md</strong> files (up to 20 MB). Files are stored privately in Cloudflare R2 and
          indexed automatically in the background by your Python worker.
        </p>

        {error && (
          <div role="alert" className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
            {error}
          </div>
        )}
        {jobMessage && (
          <div role="status" className="mt-3 rounded-lg border border-teal-200 bg-teal-50 p-3 text-sm text-teal-900">
            {jobMessage}
          </div>
        )}

        <form onSubmit={handleUpload} className="mt-4 grid gap-3 sm:grid-cols-3">
          <input
            type="file"
            accept=".pdf,.xml,.txt,.md"
            onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
            className="text-xs text-slate-700 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-100 file:px-3 file:py-2 file:text-xs file:font-medium hover:file:bg-slate-200"
          />
          <select
            value={targetProjectId}
            onChange={(e) => setTargetProjectId(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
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
            className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60"
          >
            {uploading ? "Uploading…" : "Upload & Index"}
          </button>
        </form>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-semibold text-slate-900">Available Documents</h3>
          <button
            type="button"
            onClick={loadDocs}
            className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Refresh
          </button>
        </div>
        {docs.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">No documents available yet.</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <th className="py-2 pr-4">File</th>
                  <th className="py-2 pr-4">Scope</th>
                  <th className="py-2 pr-4">Type</th>
                  <th className="py-2 pr-4">Chunks</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {docs.map((doc) => (
                  <tr key={doc.id}>
                    <td className="py-2 pr-4 font-medium text-slate-900">{doc.source_key}</td>
                    <td className="py-2 pr-4 text-xs">
                      {doc.is_shared_sample
                        ? "Shared starter"
                        : doc.project_name
                          ? `Project: ${doc.project_name}`
                          : "Personal"}
                    </td>
                    <td className="py-2 pr-4 uppercase text-xs">{doc.source_type}</td>
                    <td className="py-2 pr-4 font-mono text-xs">{doc.chunk_count}</td>
                    <td className="py-2 capitalize text-xs">{doc.ingestion_status}</td>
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
