-- BioMind: Add 'compare' input_type for multi-sequence DNA comparison mode.
-- Safe to re-run (drops old check constraint if present and recreates it).

alter table public.research_sessions
    drop constraint if exists research_sessions_input_type_check;

alter table public.research_sessions
    add constraint research_sessions_input_type_check
    check (input_type in ('sequence', 'variant', 'combined', 'compare'));
