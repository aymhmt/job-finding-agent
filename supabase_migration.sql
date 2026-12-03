create table if not exists public.app_state (
    id smallint primary key,
    profile_json jsonb not null,
    resume_text text,
    updated_at timestamptz default now()
);

create table if not exists public.job_listings (
    id text primary key,
    job_json jsonb not null,
    updated_at timestamptz default now()
);
