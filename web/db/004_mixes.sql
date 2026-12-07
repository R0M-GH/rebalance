-- Release 3: the rule holds a mix of funds (2.5x = 75% UPRO + 25% VOO in uptrends, all VOO in downtrends).
-- Apply as the owner role. Idempotent. Rows from before this release have nulls, meaning the old
-- single-fund rule: all SSO in uptrends, all VOO in downtrends.

-- Target weights on each side of the switch, as sent by the Lambda, e.g. {"UPRO": 0.75, "VOO": 0.25}.
alter table rebalance.signal_days add column if not exists mix_on jsonb;
alter table rebalance.signal_days add column if not exists mix_off jsonb;

-- The mix the rule held that day, so the ledger's `model` index follows the rule that was live then.
alter table rebalance.sleeve_days add column if not exists mix jsonb;
