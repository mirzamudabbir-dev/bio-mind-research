import { supabase } from "./supabase";

export type InputMode = "sequence" | "variant" | "combined" | "compare";
export type VariantFormat = "rsid" | "hgvs" | "genomic";

export interface CompareBlastHit {
  accession: string;
  title: string;
  identity_pct: number;
  coverage_pct: number;
  strand: string;
  evalue: number;
}

export interface CompareBlastResult {
  status: "matched" | "no_confident_match" | "no_hits";
  database: string;
  database_version: string | null;
  retrieved_at: string;
  request_id: string | null;
  note: string;
  top_confident_hit: CompareBlastHit | null;
}

export interface TaxonLineageNode {
  taxid: number | null;
  rank: string;
  name: string;
}

export interface SpeciesCandidate {
  accession: string;
  title: string;
  scientific_name: string;
  common_name: string | null;
  taxid: number | null;
  rank: string;
  blast_identity_pct: number;
  blast_coverage_pct: number;
  blast_evalue: number;
  blast_bit_score: number;
  strand: string;
  is_tied_top: boolean;
  blast_rank: number;
  dnabert2_cosine: number | null;
  dnabert2_rank: number | null;
  nt500m_cosine: number | null;
  nt500m_rank: number | null;
}

export interface SpeciesIdentification {
  status: "confirmed_species" | "ambiguous_tie" | "genus_or_close_relative" | "unidentified";
  confidence_level: "high" | "moderate" | "low" | "uncertain";
  detected_name: string | null;
  detected_rank: string | null;
  detected_taxid: number | null;
  common_name: string | null;
  taxonomy_source: string;
  lineage: TaxonLineageNode[];
  tied_species: Array<{
    scientific_name: string;
    common_name: string | null;
    taxid: number | null;
    accession: string;
    blast_identity_pct: number;
    dnabert2_cosine: number | null;
    nt500m_cosine: number | null;
  }>;
  candidates: SpeciesCandidate[];
  concordance: {
    active_methods: string[];
    top_candidate_accession: string | null;
    agreement_count: number;
    method_count: number;
    status: string;
    summary: string;
  };
  user_organism_check: {
    provided: string | null;
    status: "match" | "consistent_with_tie" | "mismatch" | "not_provided" | "unresolved";
    message: string;
  };
  database: string | null;
  retrieved_at: string;
  warnings: string[];
  methodology_note: string;
}

export interface CompareSequenceDetail {
  index: number;
  label: string;
  organism: string | null;
  genome_assembly: string | null;
  sequence_format: string;
  fasta_header: string | null;
  length: number;
  checksum_sha256: string;
  base_counts: Record<string, number>;
  gc_content_pct: number;
  at_content_pct: number;
  contains_unknown_bases: boolean;
  blast_result?: CompareBlastResult | null;
  species_identification?: SpeciesIdentification | null;
  blood_group_detection?: BloodGroupSeqResult | null;
  embedding_summary?: {
    model_id: string;
    model_revision: string;
    embedding_dim: number;
    window_count: number;
    note: string;
  } | null;
}

export interface CompareDifference {
  diff_type: "substitution" | "insertion" | "deletion";
  pos_a: number | null;
  pos_b: number | null;
  base_a: string;
  base_b: string;
  alignment_pos: number | null;
}

export interface ComparePairwise {
  index_a: number;
  index_b: number;
  label_a: string;
  label_b: string;
  alignment_method: string;
  is_identical: boolean;
  is_reverse_complement_identical: boolean;
  identity_pct: number;
  gap_excluded_identity_pct: number | null;
  kmer_jaccard_pct: number;
  aligned_length: number;
  matches: number;
  mismatches: number;
  gaps: number;
  insertions_in_b: number;
  deletions_in_b: number;
  length_diff: number;
  gc_diff_pct: number;
  longest_common_run: {
    length: number;
    start_a: number | null;
    start_b: number | null;
    sequence_preview: string;
  } | null;
  total_differences: number;
  differences: CompareDifference[];
  differences_truncated: boolean;
  aligned_a_preview: string | null;
  match_line_preview: string | null;
  aligned_b_preview: string | null;
  alignment_truncated: boolean;
  dnabert2_cosine_similarity?: number | null;
  note: string;
}

export interface ComparisonData {
  sequence_count: number;
  all_identical: boolean;
  any_identical_pair: boolean;
  any_reverse_complement_match: boolean;
  distinct_sequence_count: number;
  identical_groups: string[][];
  sequences: CompareSequenceDetail[];
  pairwise: ComparePairwise[];
  similarity_matrix: number[][];
  most_similar_pair: { label_a: string; label_b: string; identity_pct: number; alignment_method: string } | null;
  most_divergent_pair: { label_a: string; label_b: string; identity_pct: number; alignment_method: string } | null;
  equal_length: boolean;
  length_min: number;
  length_max: number;
  gc_min_pct: number;
  gc_max_pct: number;
  conserved_columns_count: number | null;
  variable_columns_count: number | null;
  conserved_positions_pct: number | null;
  variable_positions: Array<{ position: number; bases: Record<string, string> }>;
  variable_positions_truncated: boolean;
  shared_kmer_jaccard_pct: number | null;
  summary_verdict: string;
}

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
  expires_at?: string | null;
}

export interface InviteMemberResponse extends ProjectMember {
  email_sent: boolean;
  email_error?: string | null;
  invite_url?: string | null;
  already_active?: boolean;
}

export interface InvitePreview {
  project_name: string;
  invited_email: string;
  role: "editor" | "viewer";
  expires_at: string | null;
  expired: boolean;
}

export interface AcceptInviteResponse {
  project_id: number;
  project_name: string;
  role: "editor" | "viewer";
  status: "active";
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

export type DocumentAccessScope = "personal" | "projects" | "shared_all";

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
  access_scope?: DocumentAccessScope;
  shared_project_ids?: number[];
  shared_projects?: Array<{ id: number; name: string }>;
  owner_id?: string | null;
  can_manage_access?: boolean;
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

export interface EmbeddingStats {
  dim: number;
  l2_norm: number;
  mean: number;
  std: number;
  min_val: number;
  max_val: number;
  active_dims: number;
  active_dims_pct: number;
  top_10_energy_pct: number;
  concentration_ratio: number;
  signal_shape: string;
  shape_note: string;
}

export interface VariantPerturbation {
  genomic_label?: string | null;
  ref_base: string;
  alt_base: string;
  position_in_seq?: number | null;
  cosine_similarity: number;
  cosine_distance: number;
  l2_distance: number;
  relative_l2_pct: number;
  shift_tier: string;
  interpretation: string;
  note?: string;
}

export interface MaskedLmSignal {
  ref_base: string;
  alt_base: string;
  position_in_seq?: number | null;
  ref_log_prob: number;
  alt_log_prob: number;
  llr_alt_minus_ref: number;
  constraint_tier: string;
  interpretation: string;
  note?: string;
}

export interface WindowProfileItem {
  window_index: number;
  start_pos: number;
  end_pos: number;
  length_bp: number;
  token_count: number;
  bp_per_token: number | null;
  gc_pct: number;
  l2_norm: number | null;
  cosine_to_mean: number | null;
  is_outlier?: boolean;
}

export interface DnaModelSummary {
  model_id: string;
  model_revision?: string;
  device?: string | null;
  embedding_dim: number;
  sequence_length?: number;
  window_count?: number;
  total_tokens?: number;
  token_count?: number;
  max_tokens_capacity?: number;
  context_coverage_pct?: number;
  truncated?: boolean;
  bp_per_token?: number | null;
  tokenization_label?: string;
  tokenization_scheme?: string;
  tokenization_explanation?: string;
  embedding_stats?: EmbeddingStats | null;
  window_profile?: WindowProfileItem[];
  window_consistency_mean?: number | null;
  window_consistency_label?: string;
  promoter_prediction?: {
    task: string;
    label: string;
    promoter_probability: number;
    confidence_tier: string;
    model_auroc: number;
    model_mcc: number;
    explanation?: string;
    scientific_notice?: string;
  } | null;
  variant_perturbation?: VariantPerturbation | null;
  masked_lm_signal?: MaskedLmSignal | null;
  headline?: string;
  plain_language_findings?: string[];
  note?: string;
}

export interface ModelConsensus {
  models_compared: number;
  agreement_status: string;
  agreement_note: string;
  comparison_rows: Array<{
    model_name: string;
    embedding_dim: number | null;
    tokenization: string;
    coverage: string;
    l2_norm: number | null;
    signal_shape: string | null;
    variant_shift: string | null;
    extra_signal: string;
  }>;
  space_separation_note: string;
}

export interface SequenceProfile {
  length_bp: number;
  base_counts: Record<string, number>;
  base_pct: Record<string, number>;
  gc_content_pct: number;
  at_content_pct: number;
  gc_skew: number;
  at_skew: number;
  purine_pct: number;
  pyrimidine_pct: number;
  estimated_tm_c: number | null;
  tm_method: string;
  shannon_entropy_bits: number;
  complexity_tier: string;
  kmer_diversity_3mer: number | null;
  kmer_diversity_6mer: number | null;
  cpg_count: number;
  cpg_expected: number;
  cpg_obs_exp_ratio: number;
  cpg_island_like: boolean;
  cpg_enriched_short?: boolean;
  homopolymer_runs: Array<{ base: string; start_pos: number; end_pos: number; length: number }>;
  gc_profile: Array<{
    bin_index: number;
    start_pos: number;
    end_pos: number;
    length_bp: number;
    gc_pct: number;
    cpg_count: number;
  }>;
  regulatory_motifs: {
    summary: Array<{
      motif: string;
      category: string;
      description: string;
      count: number;
      first_pos: number;
    }>;
    hits: Array<{
      motif: string;
      category: string;
      strand: string;
      start_pos: number;
      end_pos: number;
      matched_seq: string;
    }>;
    regulatory_hit_count: number;
    note: string;
  };
  orfs: Array<{
    strand: string;
    frame: string;
    start_pos: number;
    end_pos: number;
    length_bp: number;
    length_aa: number;
    protein_preview: string;
    has_stop_codon: boolean;
  }>;
  plain_language_summary: string;
  note: string;
}

export interface VariantDetail {
  status: string;
  input_identifier?: string;
  source_name?: string;
  source_url?: string;
  genome_assembly?: string;
  chromosome?: string;
  start_position?: number;
  end_position?: number;
  allele_string?: string;
  most_severe_consequence?: string;
  has_conflicting_clinical_records?: boolean;
  retrieved_at?: string;
  note?: string;
  transcript_consequences?: Array<{
    gene_symbol?: string | null;
    gene_id?: string | null;
    transcript_id?: string | null;
    consequence_terms?: string[];
    impact?: string | null;
    hgvsc?: string | null;
    hgvsp?: string | null;
  }>;
  colocated_records?: Array<{
    identifier: string;
    clinical_significances?: string[];
    allele_frequency?: number | null;
  }>;
  clinvar_records?: Array<{
    variation_id?: string;
    accession?: string;
    title?: string;
    genes?: string[];
    clinical_significance?: string;
    review_status?: string;
    review_stars?: number;
    has_conflict?: boolean;
    last_evaluated?: string;
    traits?: string[];
    source_url?: string;
  }>;
  variant_id?: string;
  dataset?: string;
  allele_count?: number | null;
  allele_number?: number | null;
  allele_frequency?: number | null;
  homozygote_count?: number | null;
  exome_af?: number | null;
  genome_af?: number | null;
  populations?: Array<{
    population_id: string;
    allele_count?: number | null;
    allele_number?: number | null;
    allele_frequency?: number | null;
  }>;
  scores?: Array<{
    gene_name?: string;
    gene_id?: string;
    output_type?: string;
    variant_scorer?: string;
    raw_score?: number;
    quantile_score?: number;
  }>;
}

export interface VerificationCheckItem {
  check_name: string;
  passed: boolean;
  severity: "info" | "warning" | "error";
  message: string;
}

export interface ExecutiveMetrics {
  sequence_length_bp?: number | null;
  gc_content_pct?: number | null;
  cpg_obs_exp_ratio?: number | null;
  active_models?: string[];
  active_model_count?: number;
  database_hit_count?: number;
  citation_count?: number;
  checks_passed?: number;
  checks_total?: number;
  genome_assembly?: string | null;
  blood_group_status?: string | null;
  blood_group_abo_call?: string | null;
}

export interface BloodGroupMarkerMatch {
  rsid: string;
  gene: string;
  system: string;
  exon: string;
  cdna_label: string;
  protein_effect: string;
  source_mode: string;
  matched_via: string;
  strand_matched: string | null;
  position_in_sequence: string | null;
  observed_plus_allele: string | null;
  observed_transcript_allele: string | null;
  allele_tag: string;
  interpretation: string;
  is_proxy_only: boolean;
  source_url: string;
  sequence_label?: string;
}

export interface BloodGroupIsbtGene {
  gene: string;
  system: string;
  description: string;
  source: string;
}

export interface BloodGroupSeqResult {
  index: number;
  label: string;
  status: "marker_detected" | "locus_matched" | "gene_context_only" | "not_detected";
  confidence_level: "moderate" | "low" | "insufficient_evidence";
  abo_call: string;
  rhd_call: string;
  matched_rsids: string[];
  isbt_genes: string[];
  summary: string;
}

export interface BloodGroupDetection {
  input_type: InputMode;
  status: "marker_detected" | "locus_matched" | "gene_context_only" | "not_detected";
  confidence_level: "moderate" | "low" | "insufficient_evidence";
  abo_call: string;
  rhd_call: string;
  summary: string;
  markers_checked_count: number;
  markers_checked: string[];
  matched_markers: BloodGroupMarkerMatch[];
  isbt_genes_detected: BloodGroupIsbtGene[];
  ref_vs_alt_comparison: {
    ref_abo_signal: string;
    alt_abo_signal: string;
    ref_status: string;
    alt_status: string;
    changed_markers: Array<{ rsid: string; ref_tag: string | null; alt_tag: string | null }>;
    changes_blood_group_signal: boolean;
  } | null;
  sequence_results: BloodGroupSeqResult[];
  comparison_summary: string | null;
  limitations: string[];
  method: string;
}

export interface SpeciesPanelMatch {
  species: string;
  common_name: string | null;
  taxid: number | null;
  kingdom: string | null;
  gene: string | null;
  accession: string | null;
  similarity: number;
}

export interface SpeciesPanelResult {
  status: string;
  top_species: string | null;
  top_common_name: string | null;
  top_taxid: number | null;
  top_kingdom: string | null;
  top_similarity: number | null;
  margin_over_runner_up: number | null;
  model_id: string;
  panel_species_count: number;
  panel_loci_count: number;
  min_similarity_threshold?: number;
  matches: SpeciesPanelMatch[];
  scope_note: string;
}

export interface ProteinMatchDetail {
  uniprot_accession: string;
  entry_name: string | null;
  protein_name: string | null;
  gene_symbols: string[];
  organism_name: string | null;
  organism_common_name: string | null;
  taxid: number | null;
  lineage: string[];
  function_summary: string | null;
  subcellular_locations: string[];
  go_terms: Array<{ id: string; aspect: string; term: string }>;
  domains: Array<{ database: string; id: string; name: string }>;
  uniprot_url: string | null;
  evalue: number;
  score: number;
  frame: string;
  strand: string;
  dna_start: number;
  dna_end: number;
  peptide_len: number;
  peptide_preview?: string;
}

export interface ProteinAnalysis {
  status: "matched" | "no_hits" | "no_coding_frame";
  database: string;
  retrieved_at: string;
  note: string;
  best_match: ProteinMatchDetail | null;
  hits: Array<Record<string, unknown>>;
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
  comparison_data?: ComparisonData | null;
  sequence_profile?: SequenceProfile | null;
  model_insights?: {
    dnabert2?: DnaModelSummary | null;
    nucleotide_transformer?: DnaModelSummary | null;
    consensus?: ModelConsensus | null;
  } | null;
  blast_details?: CompareBlastResult | null;
  species_identification?: SpeciesIdentification | null;
  species_panel_result?: SpeciesPanelResult | null;
  protein_analysis?: ProteinAnalysis | null;
  blood_group_detection?: BloodGroupDetection | null;
  variant_details?: VariantDetail[];
  verification_checks?: VerificationCheckItem[];
  executive_metrics?: ExecutiveMetrics | null;
  next_steps?: string[];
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
): Promise<InviteMemberResponse> {
  const resp = await fetch(`${API_BASE}/api/v1/projects/${projectId}/members`, {
    method: "POST",
    headers: await authHeaders({ "content-type": "application/json" }),
    body: JSON.stringify({ email, role }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function resendProjectInvite(
  projectId: number,
  memberId: number,
): Promise<InviteMemberResponse> {
  const resp = await fetch(
    `${API_BASE}/api/v1/projects/${projectId}/members/${memberId}/resend`,
    {
      method: "POST",
      headers: await authHeaders(),
    },
  );
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchInvitePreview(token: string): Promise<InvitePreview> {
  const resp = await fetch(`${API_BASE}/api/v1/invites/${encodeURIComponent(token)}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function acceptInvite(token: string): Promise<AcceptInviteResponse> {
  const resp = await fetch(`${API_BASE}/api/v1/invites/${encodeURIComponent(token)}/accept`, {
    method: "POST",
    headers: await authHeaders(),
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
  accessScope?: DocumentAccessScope,
): Promise<UploadAcceptedResponse> {
  const form = new FormData();
  form.append("file", file);
  if (projectId !== null && projectId !== undefined) {
    form.append("project_id", String(projectId));
  }
  if (accessScope) {
    form.append("access_scope", accessScope);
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

export async function updateDocumentAccess(
  documentId: number,
  accessScope: DocumentAccessScope,
  projectIds: number[] = [],
): Promise<{
  document_id: number;
  source_key: string;
  access_scope: DocumentAccessScope;
  project_id: number | null;
  shared_project_ids: number[];
}> {
  const resp = await fetch(
    `${API_BASE}/api/v1/literature/documents/${documentId}/access`,
    {
      method: "PATCH",
      headers: await authHeaders({ "content-type": "application/json" }),
      body: JSON.stringify({ access_scope: accessScope, project_ids: projectIds }),
    },
  );
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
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
  accessScope?: DocumentAccessScope,
): Promise<UploadAcceptedResponse & { content_mode?: string }> {
  const resp = await fetch(`${API_BASE}/api/v1/literature/import`, {
    method: "POST",
    headers: await authHeaders({ "content-type": "application/json" }),
    body: JSON.stringify({
      identifier,
      project_id: projectId ?? null,
      access_scope: accessScope ?? null,
    }),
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
