-- Release 2: trend chart + next-close line, sleeve growth ledger, trade checklist.
-- Apply as the owner role. Idempotent.

alter table rebalance.signal_days add column if not exists line_next double precision;
alter table rebalance.signal_days add column if not exists trend jsonb;

-- One row per market day with holdings: the Roth's S&P money (sleeve fund + idle cash) and three
-- chained growth indexes that all start at 1.0 on the first row:
--   twr       time-weighted return of the actual sleeve (deposits and withdrawals drop out)
--   model     Rule F with perfect execution (SSO on risk-on days, VOO otherwise)
--   voo       just holding VOO
-- Never pruned: this is the account-growth history.
create table if not exists rebalance.sleeve_days (
  as_of      date primary key,
  value_usd  double precision not null,
  cash_usd   double precision not null,
  shares     jsonb not null,
  prices     jsonb not null,
  risk_on    boolean not null,
  twr        double precision not null,
  model      double precision not null,
  voo        double precision not null,
  created_at timestamptz not null default now()
);

-- Steps of a switch the owner has ticked as placed. plan_key identifies the plan (e.g. switch:2026-11-25).
create table if not exists rebalance.trade_marks (
  plan_key text not null,
  account  text not null,
  step     int  not null,
  done_at  timestamptz not null default now(),
  primary key (plan_key, account, step)
);

grant select, insert, update, delete on rebalance.sleeve_days, rebalance.trade_marks to rebalance_app;

alter table rebalance.sleeve_days enable row level security;
alter table rebalance.trade_marks enable row level security;
drop policy if exists app_all on rebalance.sleeve_days;
drop policy if exists app_all on rebalance.trade_marks;
create policy app_all on rebalance.sleeve_days to rebalance_app using (true) with check (true);
create policy app_all on rebalance.trade_marks to rebalance_app using (true) with check (true);
