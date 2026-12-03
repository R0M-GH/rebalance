-- Rebalance app schema. Lives in its own schema so the app's role can touch nothing else.
-- Apply as the postgres/owner role. Then create the app role with db/002_role.sql.

create schema if not exists rebalance;

-- One row per market day (latest run of the day wins).
create table if not exists rebalance.signal_days (
  as_of            date primary key,
  received_at      timestamptz not null default now(),
  risk_on          boolean not null,
  hold_ticker      text not null,
  pending_days     int not null,
  confirm_days     int not null,
  spy_close        double precision not null,
  spy_ma200        double precision not null,
  spy_vs_ma_pct    double precision not null,
  last_flip_date   date,
  prices           jsonb not null,
  flips            jsonb not null default '[]'::jsonb
);

-- Holdings as last synced. Account numbers are never stored (stripped in the Lambda).
create table if not exists rebalance.holdings (
  id          bigserial primary key,
  synced_at   timestamptz not null,
  source      text not null,
  accounts    jsonb not null,
  received_at timestamptz not null default now()
);
create index if not exists holdings_synced_at_idx on rebalance.holdings (synced_at desc);

-- Singleton: health of the AWS job and the Robinhood sync.
create table if not exists rebalance.sync_status (
  id                  int primary key default 1 check (id = 1),
  last_ingest_at      timestamptz,
  last_sync_ok_at     timestamptz,
  last_sync_error     text,
  last_sync_error_at  timestamptz
);
insert into rebalance.sync_status (id) values (1) on conflict do nothing;

-- Replay protection for signed ingests.
create table if not exists rebalance.ingest_seen (
  signature   text primary key,
  received_at timestamptz not null default now()
);

-- Every push we decided to send, keyed so the same event never notifies twice.
create table if not exists rebalance.notifications (
  key      text primary key,
  kind     text not null,
  title    text not null,
  body     text not null,
  url      text not null,
  sent_at  timestamptz not null default now(),
  devices  int not null default 0,
  error    text
);

create table if not exists rebalance.push_subscriptions (
  id            uuid primary key default gen_random_uuid(),
  endpoint      text not null unique,
  p256dh        text not null,
  auth          text not null,
  user_agent    text,
  created_at    timestamptz not null default now(),
  last_used_at  timestamptz
);

create table if not exists rebalance.auth_attempts (
  id          bigserial primary key,
  ip          text not null,
  succeeded   boolean not null,
  created_at  timestamptz not null default now()
);
create index if not exists auth_attempts_ip_idx on rebalance.auth_attempts (ip, created_at desc);
