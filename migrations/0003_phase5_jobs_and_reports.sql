-- BioMind Phase 5: Research sessions, durable async jobs, events, reports, and audit.
-- Replaces Redis/Celery completely:
--   - Cloudflare Queues delivers job IDs (at-least-once).
--   - public.research_jobs enforces idempotency & atomic lease/claim transitions.
--   - public.research_reports enforces one canonical report per session_id so
--     duplicate queue deliveries NEVER create duplicate reports.

create table if not exists public.research_sessions (
    id bigint generated always as identity primary key,
    research_id text not null unique,
    input_type text not null check (input_type in ('sequence', 'variant', 'combined')),
    research_question text not null,
    organism text,
    genome_assembly text,
    request_payload jsonb not null default '{}'::jsonb,
    status text not null default 'queued'
        check (status in ('queued', 'running', 'completed', 'failed', 'cancelled')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists research_sessions_status_idx
    on public.research_sessions (status);

create table if not exists public.research_jobs (
    id bigint generated always as identity primary key,
    job_id text not null unique,
    research_session_id bigint references public.research_sessions(id) on delete cascade,
    job_type text not null default 'research'
        check (job_type in ('research', 'literature_ingest')),
    status text not null default 'queued'
        check (status in ('queued', 'running', 'completed', 'failed', 'cancelled', 'dlq')),
    payload_ref jsonb not null default '{}'::jsonb,
    attempt_count integer not null default 0 check (attempt_count >= 0),
    max_attempts integer not null default 3 check (max_attempts >= 1),
    worker_id text,
    lease_expires_at timestamptz,
    error_category text,
    last_error text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    completed_at timestamptz
);

create index if not exists research_jobs_session_id_idx
    on public.research_jobs (research_session_id);

create index if not exists research_jobs_status_lease_idx
    on public.research_jobs (status, lease_expires_at);

create table if not exists public.job_events (
    id bigint generated always as identity primary key,
    job_id text not null references public.research_jobs(job_id) on delete cascade,
    event_type text not null,
    stage text,
    message text not null,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists job_events_job_id_idx
    on public.job_events (job_id);

create table if not exists public.agent_runs (
    id bigint generated always as identity primary key,
    research_session_id bigint not null references public.research_sessions(id) on delete cascade,
    node_name text not null,
    status text not null check (status in ('started', 'completed', 'failed', 'skipped')),
    duration_ms numeric(10, 2),
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists agent_runs_session_id_idx
    on public.agent_runs (research_session_id);

create table if not exists public.verification_results (
    id bigint generated always as identity primary key,
    research_session_id bigint not null references public.research_sessions(id) on delete cascade,
    check_name text not null,
    passed boolean not null,
    severity text not null check (severity in ('info', 'warning', 'error')),
    message text not null,
    created_at timestamptz not null default now()
);

create index if not exists verification_results_session_id_idx
    on public.verification_results (research_session_id);

create table if not exists public.research_reports (
    id bigint generated always as identity primary key,
    research_session_id bigint not null unique references public.research_sessions(id) on delete cascade,
    report_version integer not null default 1 check (report_version >= 1),
    verification_passed boolean not null default false,
    is_partial boolean not null default false,
    report_content jsonb not null,
    report_r2_key text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- Lock down all Phase 5 tables with Row-Level Security (default deny for public keys).
alter table public.research_sessions enable row level security;
alter table public.research_jobs enable row level security;
alter table public.job_events enable row level security;
alter table public.agent_runs enable row level security;
alter table public.verification_results enable row level security;
alter table public.research_reports enable row level security;
