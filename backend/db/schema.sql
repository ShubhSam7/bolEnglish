-- BolEnglish app tables (Neon Postgres). Better Auth owns "user", "session", "account", "verification".
-- Text only, no audio. Rows older than 30 days are deleted (store.purge_old), so history = last 30 days.
-- Idempotent: safe to run again (python -m backend.app.db migrate).

create table if not exists calls (
  id          uuid primary key default gen_random_uuid(),
  user_id     text not null references "user"(id) on delete cascade,
  scenario    text not null,
  level       text not null,
  started_at  timestamptz not null default now(),
  ended_at    timestamptz,
  turns       integer not null default 0,
  summary     jsonb
);
create index if not exists calls_user_started on calls (user_id, started_at desc);
-- Per-turn latency (learner silent -> tutor's first sound) with p50/p95; see backend/call/latency.py.
alter table calls add column if not exists latency jsonb;

-- One row per analysed learner turn (a feedback card).
create table if not exists turns (
  id               bigserial primary key,
  call_id          uuid not null references calls(id) on delete cascade,
  user_id          text not null references "user"(id) on delete cascade,
  turn_no          integer not null,
  transcript       text not null,          -- streaming STT text (what drove the conversation)
  verbatim         text,                   -- Whisper verbatim text (keeps mistakes)
  corrected        text,
  natural_version  text,
  fluency          jsonb,                  -- words, words_per_minute, pause_count, fillers, self_corrections
  created_at       timestamptz not null default now(),
  unique (call_id, turn_no)
);
create index if not exists turns_user_created on turns (user_id, created_at desc);

-- One row per mistake in a turn.
create table if not exists mistakes (
  id           bigserial primary key,
  call_id      uuid not null references calls(id) on delete cascade,
  user_id      text not null references "user"(id) on delete cascade,
  turn_no      integer not null,
  original     text not null,
  corrected    text not null,
  type         text not null,
  rule         text not null default '',
  impact       text not null default 'medium',
  explanation  text not null default '',
  created_at   timestamptz not null default now()
);
create index if not exists mistakes_user_created on mistakes (user_id, created_at desc);

-- What kind of call it was: free talk, a 60-second sprint or a roleplay mission, and its focus topic.
alter table calls add column if not exists mode text not null default 'free';
alter table calls add column if not exists topic text;
-- The tutor's spoken reply to this turn (for the post-call transcript).
alter table turns add column if not exists tutor_reply text;

-- Onboarding choices. Kept beyond the 30-day window (it is a setting, not history).
create table if not exists user_profiles (
  user_id          text primary key references "user"(id) on delete cascade,
  topics           jsonb not null default '[]'::jsonb,
  level            text not null default 'intermediate',
  daily_goal_mins  integer not null default 10,
  onboarded_at     timestamptz,
  updated_at       timestamptz not null default now()
);
