-- BioMind Phase 6.1: User profiles, collaborative team projects, and scoped RAG uploads.
-- Uses Supabase Auth (auth.users) — no custom passwords, no Redis, no Celery.

create table if not exists public.profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    email text not null unique,
    display_name text,
    institution text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists public.projects (
    id bigint generated always as identity primary key,
    name text not null,
    description text,
    owner_id uuid not null references public.profiles(id) on delete cascade,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists projects_owner_id_idx
    on public.projects (owner_id);

create table if not exists public.project_members (
    id bigint generated always as identity primary key,
    project_id bigint not null references public.projects(id) on delete cascade,
    user_id uuid references public.profiles(id) on delete cascade,
    invited_email text not null,
    role text not null check (role in ('owner', 'editor', 'viewer')),
    status text not null default 'active' check (status in ('active', 'invited')),
    created_at timestamptz not null default now(),
    constraint project_members_unique_email unique (project_id, invited_email)
);

create index if not exists project_members_project_id_idx
    on public.project_members (project_id);

create index if not exists project_members_user_id_idx
    on public.project_members (user_id);

create index if not exists project_members_email_idx
    on public.project_members (lower(invited_email));

-- Scope research sessions, uploaded files, and documents by user/project.
alter table public.research_sessions
    add column if not exists user_id uuid references public.profiles(id) on delete set null,
    add column if not exists project_id bigint references public.projects(id) on delete set null;

create index if not exists research_sessions_user_id_idx
    on public.research_sessions (user_id);

create index if not exists research_sessions_project_id_idx
    on public.research_sessions (project_id);

alter table public.uploaded_files
    add column if not exists user_id uuid references public.profiles(id) on delete set null,
    add column if not exists project_id bigint references public.projects(id) on delete set null;

create index if not exists uploaded_files_user_id_idx
    on public.uploaded_files (user_id);

create index if not exists uploaded_files_project_id_idx
    on public.uploaded_files (project_id);

alter table public.documents
    add column if not exists user_id uuid references public.profiles(id) on delete set null,
    add column if not exists project_id bigint references public.projects(id) on delete set null,
    add column if not exists is_shared_sample boolean not null default false;

create index if not exists documents_user_id_idx
    on public.documents (user_id);

create index if not exists documents_project_id_idx
    on public.documents (project_id);

-- Mark existing starter PDFs as shared samples visible to all users.
update public.documents
set is_shared_sample = true
where source_key in ('paper1.pdf', 'paper2.pdf', 'paper3.pdf')
  and user_id is null
  and project_id is null;

-- Auto-create profile row and link pending email invites whenever a user signs up.
create or replace function public.handle_new_auth_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    insert into public.profiles (id, email, display_name)
    values (
        new.id,
        lower(new.email),
        coalesce(nullif(trim(new.raw_user_meta_data ->> 'display_name'), ''), split_part(new.email, '@', 1))
    )
    on conflict (id) do update
    set email = excluded.email,
        updated_at = now();

    update public.project_members
    set user_id = new.id,
        status = 'active'
    where lower(invited_email) = lower(new.email)
      and user_id is null;

    return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_auth_user();

-- Lock down new tables with Row-Level Security (default deny for direct browser keys).
alter table public.profiles enable row level security;
alter table public.projects enable row level security;
alter table public.project_members enable row level security;
