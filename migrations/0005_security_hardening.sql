-- BioMind security hardening:
-- 1. Lock down LangGraph checkpoint tables in public with RLS (default deny over PostgREST).
-- 2. Revoke direct RPC execute permissions on trigger function public.handle_new_auth_user().

alter table if exists public.checkpoints enable row level security;
alter table if exists public.checkpoint_blobs enable row level security;
alter table if exists public.checkpoint_writes enable row level security;
alter table if exists public.checkpoint_migrations enable row level security;

revoke execute on function public.handle_new_auth_user() from public, anon, authenticated;
