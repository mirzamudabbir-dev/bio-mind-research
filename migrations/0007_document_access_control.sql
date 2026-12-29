-- BioMind Migration 0007: Granular document access control (personal, multi-project, shared_all).
-- Follows Supabase Postgres best practices:
-- - Explicit CHECK constraint on access_scope
-- - Normalized join table for multi-project sharing
-- - Indexed foreign keys
-- - RLS enabled (default deny for direct browser keys)

alter table public.documents
    add column if not exists access_scope text not null default 'personal';

do $$
begin
    if not exists (
        select 1
        from pg_constraint
        where conname = 'documents_access_scope_check'
          and conrelid = 'public.documents'::regclass
    ) then
        alter table public.documents
            add constraint documents_access_scope_check
            check (access_scope in ('personal', 'projects', 'shared_all'));
    end if;
end $$;

create index if not exists documents_access_scope_idx
    on public.documents (access_scope);

create table if not exists public.document_project_shares (
    id bigint generated always as identity primary key,
    document_id bigint not null references public.documents(id) on delete cascade,
    project_id bigint not null references public.projects(id) on delete cascade,
    shared_by uuid references public.profiles(id) on delete set null,
    created_at timestamptz not null default now(),
    constraint document_project_shares_unique unique (document_id, project_id)
);

create index if not exists document_project_shares_document_id_idx
    on public.document_project_shares (document_id);

create index if not exists document_project_shares_project_id_idx
    on public.document_project_shares (project_id);

create index if not exists document_project_shares_shared_by_idx
    on public.document_project_shares (shared_by);

alter table public.document_project_shares enable row level security;

-- Backfill any existing project-scoped docs into document_project_shares.
insert into public.document_project_shares (document_id, project_id, shared_by)
select d.id, d.project_id, d.user_id
from public.documents d
where d.project_id is not null
on conflict (document_id, project_id) do nothing;

-- Per user request: make all current RAG DB documents available across all projects and personal.
-- Keeps is_shared_sample untouched so user-uploaded docs remain manageable and deletable.
update public.documents
set access_scope = 'shared_all',
    updated_at = now()
where access_scope <> 'shared_all';
