-- BioMind Migration 0008: Secure tokenized project invites (Gmail invite links).
-- Prevents email-squatting auto-join: signing up with an invited email NO LONGER
-- grants project access automatically. Users must open the unique single-use invite
-- link sent to their email and authenticate with that verified email address.

alter table public.project_members
    add column if not exists invite_token_hash text,
    add column if not exists invite_expires_at timestamptz,
    add column if not exists invited_by uuid references public.profiles(id) on delete set null,
    add column if not exists accepted_at timestamptz;

create unique index if not exists project_members_invite_token_hash_idx
    on public.project_members (invite_token_hash)
    where invite_token_hash is not null;

create index if not exists project_members_invited_by_idx
    on public.project_members (invited_by);

-- Stop auto-linking pending project invites solely by matching email on signup.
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

    return new;
end;
$$;

revoke execute on function public.handle_new_auth_user() from public, anon, authenticated;

-- Defense in depth: ensure RLS stays enabled on project_members.
alter table public.project_members enable row level security;
