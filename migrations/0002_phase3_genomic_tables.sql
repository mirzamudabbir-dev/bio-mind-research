-- BioMind Phase 3: Genomic sequences, DNABERT-2 (768-dim) embeddings, genes, and variants.
-- Strict embedding separation:
--   - public.document_chunks.embedding uses extensions.vector(384) (BGE text only)
--   - public.sequence_embeddings.embedding uses extensions.vector(768) (DNABERT-2 DNA only)
-- Never mix or cosine-compare these two spaces.

create table if not exists public.genes (
    id bigint generated always as identity primary key,
    gene_symbol text not null,
    ensembl_gene_id text,
    organism text not null,
    genome_assembly text not null,
    chromosome text,
    start_position bigint check (start_position is null or start_position >= 1),
    end_position bigint check (end_position is null or end_position >= 1),
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now(),
    constraint genes_identity_unique unique (gene_symbol, organism, genome_assembly)
);

create index if not exists genes_ensembl_id_idx
    on public.genes (ensembl_gene_id);

create table if not exists public.variants (
    id bigint generated always as identity primary key,
    gene_id bigint references public.genes(id) on delete set null,
    input_identifier text not null,
    representation text not null check (representation in ('rsid', 'hgvs', 'genomic')),
    rsid text,
    hgvs text,
    organism text,
    genome_assembly text,
    chromosome text,
    position bigint check (position is null or position >= 1),
    reference_allele text,
    alternate_allele text,
    created_at timestamptz not null default now()
);

create index if not exists variants_gene_id_idx
    on public.variants (gene_id);

create index if not exists variants_rsid_idx
    on public.variants (rsid);

create index if not exists variants_coord_idx
    on public.variants (genome_assembly, chromosome, position);

create table if not exists public.variant_annotations (
    id bigint generated always as identity primary key,
    variant_id bigint not null references public.variants(id) on delete cascade,
    source_name text not null,
    source_url text,
    source_version text,
    genome_assembly text not null,
    status text not null check (status in ('annotated', 'not_found')),
    most_severe_consequence text,
    has_conflicting_clinical_records boolean not null default false,
    clinical_significance text,
    review_status text,
    allele_frequency double precision,
    transcript_consequences jsonb not null default '[]'::jsonb,
    colocated_records jsonb not null default '[]'::jsonb,
    raw_payload jsonb,
    note text,
    retrieved_at timestamptz not null default now()
);

create index if not exists variant_annotations_variant_id_idx
    on public.variant_annotations (variant_id);

create table if not exists public.sequence_analyses (
    id bigint generated always as identity primary key,
    sequence_checksum text not null,
    sequence_format text not null check (sequence_format in ('raw', 'fasta')),
    sequence_length integer not null check (sequence_length >= 1),
    organism text,
    genome_assembly text,
    fasta_header text,
    blast_status text check (blast_status in ('matched', 'no_confident_match', 'no_hits')),
    blast_database text,
    blast_database_version text,
    blast_top_accession text,
    blast_top_title text,
    blast_identity_pct double precision,
    blast_coverage_pct double precision,
    blast_strand text check (blast_strand in ('+', '-', 'unknown')),
    blast_request_id text,
    blast_raw_hits jsonb not null default '[]'::jsonb,
    note text,
    retrieved_at timestamptz,
    created_at timestamptz not null default now()
);

create index if not exists sequence_analyses_checksum_idx
    on public.sequence_analyses (sequence_checksum);

create table if not exists public.sequence_embeddings (
    id bigint generated always as identity primary key,
    sequence_analysis_id bigint not null references public.sequence_analyses(id) on delete cascade,
    model_name text not null,
    model_revision text not null,
    dtype_name text not null,
    device text not null,
    embedding_dim integer not null check (embedding_dim = 768),
    window_index integer not null check (window_index >= 0),
    start_pos integer not null check (start_pos >= 1),
    end_pos integer not null check (end_pos >= start_pos),
    strand text not null default '+' check (strand in ('+', '-')),
    token_count integer not null check (token_count >= 1),
    embedding extensions.vector(768) not null,
    sequence_checksum text not null,
    created_at timestamptz not null default now(),
    constraint sequence_embeddings_window_unique unique (
        sequence_analysis_id,
        model_name,
        model_revision,
        window_index
    )
);

create index if not exists sequence_embeddings_analysis_id_idx
    on public.sequence_embeddings (sequence_analysis_id);

-- Lock down all Phase 3 tables with Row-Level Security (default deny for public keys).
alter table public.genes enable row level security;
alter table public.variants enable row level security;
alter table public.variant_annotations enable row level security;
alter table public.sequence_analyses enable row level security;
alter table public.sequence_embeddings enable row level security;
