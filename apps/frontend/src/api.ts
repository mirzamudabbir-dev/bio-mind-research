import { supabase } from "./supabase";

export type InputMode = "sequence" | "variant" | "combined";
export type VariantFormat = "rsid" | "hgvs" | "genomic";

export interface UserProfile {
  id: string;
  email: string;
  display_name: string | null;
  institution: string | null;
  created_at: string;
}

export interface ProjectSummary {
  id: number;
  name: string;
  description: string | null;
  owner_id: string;
  role: "owner" | "editor" | "viewer";
  member_count: number;
  session_count: number;
  document_count: number;
  created_at: string;
}

export interface ProjectMember {
  id: number;
  email: string;
  role: "owner" | "editor" | "viewer";
  status: "active" | "invited";
  user_id: string | null;
  display_name: string | null;
}

export interface SavedSessionItem {
  research_id: string;
  input_type: InputMode;
  research_question: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  project_id: number | null;
  project_name: string | null;
  owner_id: string | null;
  owner_name: string | null;
  request_payload: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDoc {
  id: number;
  source_key: string;
  source_type: string;
  title: string | null;
  ingestion_status: string;
  chunk_count: number;
  project_id: number | null;
  project_name: string | null;
  is_shared_sample: boolean;
  error_message: string | null;
  created_at: string;
}

export interface ProjectDetail {
  id: number;
  name: string;
  description: string | null;
  owner_id: string;
  role: "owner" | "editor" | "viewer";
  members: ProjectMember[];
  sessions: SavedSessionItem[];
  documents: KnowledgeDoc[];
}

export interface JobAcceptedResponse {
  research_id: string;
  job_id: string;
  status: string;
  queue_published: boolean;
  project_id: number | null;
}

export interface ResearchStatusResponse {
  research_id: string;
  input_type: InputMode;
  research_question: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  job_id: string | null;
  job_status: string | null;
  attempt_count: number | null;
  last_error: string | null;
}

export interface JobEvent {
  event_type: string;
  stage: string | null;
  message: string;
  created_at: string;
}

export interface CitationItem {
  index: number;
  source_key: string | null;
  section_title: string | null;
  page_start: number | null;
  doi: string | null;
  pmid: string | null;
  rrf_score: number | null;
  rerank_score: number | null;
}

export interface StructuredReport {
  research_id: string;
  input_type: InputMode;
  research_question: string;
  database_annotated_facts: string[];
  computed_results: string[];
  literature_supported_findings: string[];
  interpretation: string;
  uncertainty_and_limitations: string[];
  citations: CitationItem[];
  verification_passed: boolean;
  is_partial: boolean;
  disclaimer: string;
}

export interface ReportEnvelope {
  report_version: number;
  verification_passed: boolean;
  is_partial: boolean;
  report_r2_key: string | null;
  updated_at: string;
  report: StructuredReport;
}

export interface UploadAcceptedResponse {
  job_id: string;
  uploaded_file_id: number;
  filename: string;
  project_id: number | null;
  status: string;
  queue_published: boolean;
}

export interface IngestJobStatus {
  job_id: string;
  status: string;
  filename: string | null;
  last_error: string | null;
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

async function authHeaders(extra?: Record<string, string>): Promise<Record<string, string>> {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  if (supabase) {
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token;
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

async function parseError(resp: Response): Promise<string> {
  try {
    const data = await resp.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) {
      return data.detail
        .map((item: { msg?: string }) => item.msg || JSON.stringify(item))
        .join(" ");
    }
    if (typeof data?.error === "string") return data.error;
  } catch {
    // ignore JSON error
  }
  return `Request failed with status ${resp.status}.`;
}

export async function fetchProfile(): Promise<UserProfile> {
  const resp = await fetch(`${API_BASE}/api/v1/me`, { headers: await authHeaders() });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function updateProfile(payload: {
  display_name?: string;
  institution?: string;
}): Promise<UserProfile> {
  const resp = await fetch(`${API_BASE}/api/v1/me`, {
    method: "PATCH",
    headers: await authHeaders({ "content-type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchProjects(): Promise<ProjectSummary[]> {
  const resp = await fetch(`${API_BASE}/api/v1/projects`, { headers: await authHeaders() });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.projects ?? [];
}

export async function createProject(name: string, description?: string): Promise<ProjectSummary> {
  const resp = await fetch(`${API_BASE}/api/v1/projects`, {
    method: "POST",
    headers: await authHeaders({ "content-type": "application/json" }),
    body: JSON.stringify({ name, description: description || null }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchProjectDetail(projectId: number): Promise<ProjectDetail> {
  const resp = await fetch(`${API_BASE}/api/v1/projects/${projectId}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function inviteProjectMember(
  projectId: number,
  email: string,
  role: "editor" | "viewer",
): Promise<ProjectMember> {
  const resp = await fetch(`${API_BASE}/api/v1/projects/${projectId}/members`, {
    method: "POST",
    headers: await authHeaders({ "content-type": "application/json" }),
    body: JSON.stringify({ email, role }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchResearchHistory(projectId?: number | null): Promise<SavedSessionItem[]> {
  const qs = projectId ? `?project_id=${projectId}` : "";
  const resp = await fetch(`${API_BASE}/api/v1/research${qs}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.sessions ?? [];
}

export async function submitResearch(payload: Record<string, unknown>): Promise<JobAcceptedResponse> {
  const resp = await fetch(`${API_BASE}/api/v1/research`, {
    method: "POST",
    headers: await authHeaders({ "content-type": "application/json" }),
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchResearchStatus(researchId: string): Promise<ResearchStatusResponse> {
  const resp = await fetch(`${API_BASE}/api/v1/research/${encodeURIComponent(researchId)}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchResearchEvents(researchId: string): Promise<JobEvent[]> {
  const resp = await fetch(`${API_BASE}/api/v1/research/${encodeURIComponent(researchId)}/events`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.events ?? [];
}

export async function fetchResearchReport(researchId: string): Promise<ReportEnvelope | null> {
  const resp = await fetch(`${API_BASE}/api/v1/research/${encodeURIComponent(researchId)}/report`, {
    headers: await authHeaders(),
  });
  if (resp.status === 409) return null;
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function cancelResearch(researchId: string): Promise<void> {
  const resp = await fetch(`${API_BASE}/api/v1/research/${encodeURIComponent(researchId)}/cancel`, {
    method: "POST",
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
}

export async function fetchKnowledgeDocuments(projectId?: number | null): Promise<KnowledgeDoc[]> {
  const qs = projectId ? `?project_id=${projectId}` : "";
  const resp = await fetch(`${API_BASE}/api/v1/literature/documents${qs}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.documents ?? [];
}

export async function uploadKnowledgeDocument(
  file: File,
  projectId?: number | null,
): Promise<UploadAcceptedResponse> {
  const form = new FormData();
  form.append("file", file);
  if (projectId !== null && projectId !== undefined) {
    form.append("project_id", String(projectId));
  }
  const resp = await fetch(`${API_BASE}/api/v1/literature/ingest`, {
    method: "POST",
    headers: await authHeaders(),
    body: form,
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchIngestJobStatus(jobId: string): Promise<IngestJobStatus> {
  const resp = await fetch(`${API_BASE}/api/v1/literature/ingest/${encodeURIComponent(jobId)}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function removeProjectMember(projectId: number, memberId: number): Promise<void> {
  const resp = await fetch(
    `${API_BASE}/api/v1/projects/${projectId}/members/${memberId}`,
    {
      method: "DELETE",
      headers: await authHeaders(),
    },
  );
  if (!resp.ok) throw new Error(await parseError(resp));
}

export async function deleteKnowledgeDocument(documentId: number): Promise<void> {
  const resp = await fetch(`${API_BASE}/api/v1/literature/documents/${documentId}`, {
    method: "DELETE",
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
}

export async function fetchReportDownloadUrl(
  researchId: string,
): Promise<{ download_url: string; object_key: string; expires_in_seconds: number }> {
  const resp = await fetch(
    `${API_BASE}/api/v1/research/${encodeURIComponent(researchId)}/report/download-url`,
    { headers: await authHeaders() },
  );
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export interface EuropePmcHit {
  pmid: string | null;
  pmcid: string | null;
  doi: string | null;
  title: string;
  authors: string | null;
  journal: string | null;
  pub_year: string | null;
  is_open_access: boolean;
  has_pdf: boolean;
  source_url: string;
}

export interface LiteraturePassage {
  chunk_id: number;
  document_id: number;
  source_key: string;
  title: string | null;
  section_title: string | null;
  page_start: number | null;
  text: string;
  rrf_score: number;
  rerank_score: number | null;
}

export async function searchEuropePmc(query: string, limit = 6): Promise<EuropePmcHit[]> {
  const qs = new URLSearchParams({ q: query, limit: String(limit) });
  const resp = await fetch(`${API_BASE}/api/v1/literature/europepmc/search?${qs}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data = await resp.json();
  return data.results ?? [];
}

export async function importEuropePmcPaper(
  identifier: string,
  projectId?: number | null,
): Promise<UploadAcceptedResponse & { content_mode?: string }> {
  const resp = await fetch(`${API_BASE}/api/v1/literature/import`, {
    method: "POST",
    headers: await authHeaders({ "content-type": "application/json" }),
    body: JSON.stringify({ identifier, project_id: projectId ?? null }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function searchKnowledgeBase(
  query: string,
  topK = 5,
  projectId?: number | null,
): Promise<{ query: string; duration_ms: number; passages: LiteraturePassage[] }> {
  const qs = new URLSearchParams({ q: query, top_k: String(topK) });
  if (projectId !== null && projectId !== undefined) {
    qs.set("project_id", String(projectId));
  }
  const resp = await fetch(`${API_BASE}/api/v1/literature/search?${qs}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}
