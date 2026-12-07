-- Release 4: live checks (every 30 min in market hours, and "Sync now").
-- Apply as the owner role. Idempotent.

-- The latest intraday quote and "if it closed now" preview. One row; each live run overwrites it.
create table if not exists rebalance.live_quote (
  id          int primary key default 1 check (id = 1),
  received_at timestamptz not null default now(),
  quote_at    timestamptz not null,
  spy         double precision not null,
  line        double precision not null,
  prices      jsonb not null,
  -- {risk_on, pending_days, flips, spy_vs_ma_pct}, or null when today's close is already counted
  preview     jsonb
);
grant select, insert, update on rebalance.live_quote to rebalance_app;
alter table rebalance.live_quote enable row level security;
drop policy if exists app_all on rebalance.live_quote;
create policy app_all on rebalance.live_quote for all to rebalance_app using (true) with check (true);

-- "Sync now" is rate limited: one request per minute, claimed atomically.
alter table rebalance.sync_status add column if not exists last_manual_sync_at timestamptz;
