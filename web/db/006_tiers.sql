-- Release 5: three tiers (uptrend+calm 2.5x, uptrend+turbulent 1x, downtrend 0.5x).
-- Apply as the owner role. Idempotent. Older rows have nulls: tier then follows risk_on (up / down)
-- and the mix follows mix_on / mix_off.

alter table rebalance.signal_days add column if not exists tier text check (tier in ('up', 'turbulent', 'down'));
alter table rebalance.signal_days add column if not exists mix jsonb;          -- what the rule holds that day
alter table rebalance.signal_days add column if not exists mix_mid jsonb;      -- uptrend + turbulent target
alter table rebalance.signal_days add column if not exists calm boolean;       -- swing signal (confirmed)
alter table rebalance.signal_days add column if not exists vol20 double precision;   -- % a year, 20 sessions
alter table rebalance.signal_days add column if not exists vol_limit double precision;
alter table rebalance.signal_days add column if not exists vol_pending int;
