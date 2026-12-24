-- BioMind Phase 2: Persistent RAG tables (PostgreSQL + pgvector + Full-Text Search)
-- Note: DNABERT-2 768-dim DNA vectors are intentionally NOT stored in document_chunks.
-- document_chunks.embedding holds ONLY 384-dim BGE-small-en-v1.5 text embeddings.
-- Exact pgvector search is the initial baseline (no HNSW index until justified).

create table if not exists public.uploaded_files (
    id bigint generated always as identity primary key,
    bucket_name text not null,
    object_key text not null,
    original_filename text not null,
    content_type text not null,
    size_bytes bigint not null check (size_bytes >= 0),
    checksum_sha256 text not null,
    version integer not null default 1 check (version >= 1),
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    constraint uploaded_files_bucket_key_unique unique (bucket_name, object_key)
);

create index if not exists uploaded_files_checksum_idx
    on public.uploaded_files (checksum_sha256);

create table if not exists public.publications (
    id bigint generated always as identity primary key,
    pmid text unique,
    pmcid text unique,
    doi text unique,
    title text,
    authors jsonb not null default '[]'::jsonb,
    journal text,
    publication_date date,
    source_url text,
    license text,
    retrieved_at timestamptz not null default now(),
    metadata jsonb not null default '{}'::jsonb
);

create table if not exists public.documents (
    id bigint generated always as identity primary key,
    uploaded_file_id bigint references public.uploaded_files(id) on delete set null,
    publication_id bigint references public.publications(id) on delete set null,
    source_key text not null,
    source_type text not null,
    title text,
    content_checksum text not null,
    parser_version text not null,
    embedding_model text not null,
    embedding_revision text not null,
    ingestion_status text not null default 'pending'
        check (ingestion_status in ('pending', 'processing', 'completed', 'failed')),
    chunk_count integer not null default 0 check (chunk_count >= 0),
    error_message text,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint documents_idempotency_unique unique (
        source_key,
        content_checksum,
        parser_version,
        embedding_model,
        embedding_revision
    )
);

create index if not exists documents_uploaded_file_id_idx
    on public.documents (uploaded_file_id);

create index if not exists documents_publication_id_idx
    on public.documents (publication_id);

create index if not exists documents_status_idx
    on public.documents (ingestion_status);

create table if not exists public.document_chunks (
    id bigint generated always as identity primary key,
    document_id bigint not null references public.documents(id) on delete cascade,
    chunk_index integer not null check (chunk_index >= 0),
    section_title text,
    page_start integer check (page_start is null or page_start >= 1),
    page_end integer check (page_end is null or page_end >= 1),
    chunk_text text not null,
    embedding extensions.vector(384) not null,
    embedding_model text not null,
    embedding_revision text not null,
    search_vector tsvector generated always as (
        to_tsvector('english', coalesce(section_title, '') || ' ' || chunk_text)
    ) stored,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    constraint document_chunks_doc_chunk_unique unique (document_id, chunk_index),
    constraint document_chunks_page_range_check check (
        page_start is null or page_end is null or page_end >= page_start
    )
);

create index if not exists document_chunks_document_id_idx
    on public.document_chunks (document_id);

create index if not exists document_chunks_search_vector_gin_idx
    on public.document_chunks using gin (search_vector);

create index if not exists document_chunks_metadata_gin_idx
    on public.document_chunks using gin (metadata jsonb_path_ops);

create table if not exists public.source_records (
    id bigint generated always as identity primary key,
    source_name text not null,
    external_id text not null,
    record_type text not null,
    source_version text,
    source_url text,
    content_checksum text,
    payload jsonb not null default '{}'::jsonb,
    retrieved_at timestamptz not null default now(),
    constraint source_records_identity_unique unique (source_name, external_id, record_type)
);

create table if not exists public.retrieval_runs (
    id bigint generated always as identity primary key,
    query_text text not null,
    embedding_model text not null,
    embedding_revision text not null,
    reranker_model text,
    reranker_revision text,
    rrf_k integer not null default 60 check (rrf_k >= 1),
    dense_top_k integer not null check (dense_top_k >= 0),
    sparse_top_k integer not null check (sparse_top_k >= 0),
    final_top_k integer not null check (final_top_k >= 0),
    filters jsonb not null default '{}'::jsonb,
    duration_ms numeric(10, 2),
    created_at timestamptz not null default now()
);

create table if not exists public.retrieval_results (
    id bigint generated always as identity primary key,
    retrieval_run_id bigint not null references public.retrieval_runs(id) on delete cascade,
    chunk_id bigint not null references public.document_chunks(id) on delete cascade,
    dense_rank integer check (dense_rank is null or dense_rank >= 1),
    dense_score double precision,
    sparse_rank integer check (sparse_rank is null or sparse_rank >= 1),
    sparse_score double precision,
    rrf_score double precision not null,
    rerank_score double precision,
    final_rank integer not null check (final_rank >= 1),
    constraint retrieval_results_run_chunk_unique unique (retrieval_run_id, chunk_id)
);

create index if not exists retrieval_results_run_id_idx
    on public.retrieval_results (retrieval_run_id);

create index if not exists retrieval_results_chunk_id_idx
    on public.retrieval_results (chunk_id);

-- Lock down all Phase 2 tables with Row-Level Security (default deny for public keys).
-- Only trusted server-side backend connections access these tables in Phase 2.
alter table public.uploaded_files enable row level security;
alter table public.publications enable row level security;
alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;
alter table public.source_records enable row level security;
alter table public.retrieval_runs enable row level security;
alter table public.retrieval_results enable row level security;
