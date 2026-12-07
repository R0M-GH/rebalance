import 'server-only'
import { sql } from '@/lib/db'
import type { Account, Flip, Live, LivePayload, Payload, Signal, Trend } from '@/lib/ingest/schema'
import { nextSleeveDay, type SleeveDay } from '@/lib/ledger'
import { currentMix } from '@/lib/mix'
import type { PushDevice } from '@/lib/notify/webpush'

/** Every query the app runs. All schema-qualified; the DB role can reach nothing else. */

export type StoredSignal = Signal & {
  received_at: Date
  prices: Record<string, number>
  flips: Flip[]
  line_next: number | null
  trend: Trend | null
}
export type StoredLive = Omit<Live, 'at'> & { quote_at: Date; received_at: Date }
export type StoredHoldings = { synced_at: Date; source: string; accounts: Account[] }
export type SyncStatus = {
  last_ingest_at: Date | null
  last_sync_ok_at: Date | null
  last_sync_error: string | null
  last_sync_error_at: Date | null
}
export type SentNotice = { key: string; kind: string; title: string; body: string; sent_at: Date; devices: number; error: string | null }

const isoDate = (d: unknown): string | null => {
  if (d == null) return null
  if (d instanceof Date) return d.toISOString().slice(0, 10)
  return String(d).slice(0, 10)
}

type SignalRow = Omit<StoredSignal, 'as_of' | 'last_flip_date' | 'ma_window'> & { as_of: Date | string; last_flip_date: Date | string | null }
type SleeveRow = Omit<SleeveDay, 'as_of'> & { as_of: Date | string }

const toSleeveDay = (row: SleeveRow): SleeveDay => ({ ...row, as_of: isoDate(row.as_of)! })

function toSignal(row: SignalRow): StoredSignal {
  return { ...row, as_of: isoDate(row.as_of)!, last_flip_date: isoDate(row.last_flip_date), ma_window: 200 }
}

export async function latestSignal(): Promise<StoredSignal | null> {
  const [row] = await sql()<SignalRow[]>`select * from rebalance.signal_days order by as_of desc limit 1`
  return row ? toSignal(row) : null
}

/** The latest stored day strictly before `asOf` (the comparison point for a flip). */
export async function signalBefore(asOf: string): Promise<Pick<Signal, 'as_of' | 'risk_on' | 'tier'> | null> {
  const [row] = await sql()<{ as_of: Date; risk_on: boolean; tier: Signal['tier'] }[]>`
    select as_of, risk_on, tier from rebalance.signal_days where as_of < ${asOf} order by as_of desc limit 1`
  return row ? { as_of: isoDate(row.as_of)!, risk_on: row.risk_on, tier: row.tier ?? null } : null
}

export async function recentSignals(limit = 30): Promise<StoredSignal[]> {
  const rows = await sql()<SignalRow[]>`select * from rebalance.signal_days order by as_of desc limit ${limit}`
  return rows.map(toSignal)
}

export async function latestHoldings(): Promise<StoredHoldings | null> {
  const [row] = await sql()<StoredHoldings[]>`
    select synced_at, source, accounts from rebalance.holdings order by synced_at desc limit 1`
  return row ?? null
}

export async function syncStatus(): Promise<SyncStatus> {
  const [row] = await sql()<SyncStatus[]>`
    select last_ingest_at, last_sync_ok_at, last_sync_error, last_sync_error_at from rebalance.sync_status where id = 1`
  return row ?? { last_ingest_at: null, last_sync_ok_at: null, last_sync_error: null, last_sync_error_at: null }
}

/** Replay guard: false if this exact signature was already accepted. Old rows are swept. */
export async function claimIngest(signature: string): Promise<boolean> {
  await sql()`delete from rebalance.ingest_seen where received_at < now() - interval '1 day'`
  const rows = await sql()`
    insert into rebalance.ingest_seen (signature) values (${signature}) on conflict do nothing returning signature`
  return rows.length === 1
}

/** Stores one ingest atomically: the day's signal, holdings + growth ledger if any, and sync health. */
export async function saveIngest(p: Payload, sleeveKinds: string[]): Promise<SyncStatus> {
  const s = p.signal
  const trend = p.trend ?? null
  return sql().begin(async (tx) => {
    await tx`
      insert into rebalance.signal_days
        (as_of, risk_on, hold_ticker, pending_days, confirm_days, spy_close, spy_ma200, spy_vs_ma_pct, last_flip_date, prices, flips,
         line_next, trend, mix_on, mix_off, mix_mid, mix, tier, calm, vol20, vol_limit, vol_pending)
      values
        (${s.as_of}, ${s.risk_on}, ${s.hold_ticker}, ${s.pending_days}, ${s.confirm_days}, ${s.spy_close}, ${s.spy_ma200},
         ${s.spy_vs_ma_pct}, ${s.last_flip_date}, ${tx.json(p.prices)}, ${tx.json(p.flips)},
         ${s.line_next ?? null}, ${trend ? tx.json(trend) : null}, ${s.mix_on ? tx.json(s.mix_on) : null},
         ${s.mix_off ? tx.json(s.mix_off) : null}, ${s.mix_mid ? tx.json(s.mix_mid) : null}, ${s.mix ? tx.json(s.mix) : null},
         ${s.tier ?? null}, ${s.calm ?? null}, ${s.vol20 ?? null}, ${s.vol_limit ?? null}, ${s.vol_pending ?? null})
      on conflict (as_of) do update set
        received_at = now(), risk_on = excluded.risk_on, hold_ticker = excluded.hold_ticker,
        pending_days = excluded.pending_days, confirm_days = excluded.confirm_days, spy_close = excluded.spy_close,
        spy_ma200 = excluded.spy_ma200, spy_vs_ma_pct = excluded.spy_vs_ma_pct, last_flip_date = excluded.last_flip_date,
        prices = excluded.prices, flips = excluded.flips, line_next = excluded.line_next, trend = excluded.trend,
        mix_on = excluded.mix_on, mix_off = excluded.mix_off, mix_mid = excluded.mix_mid, mix = excluded.mix,
        tier = excluded.tier, calm = excluded.calm, vol20 = excluded.vol20, vol_limit = excluded.vol_limit,
        vol_pending = excluded.vol_pending`

    if (p.holdings) {
      await tx`
        insert into rebalance.holdings (synced_at, source, accounts)
        values (${p.holdings.synced_at}, ${p.holdings.source}, ${tx.json(p.holdings.accounts)})`
      await tx`delete from rebalance.holdings where synced_at < now() - interval '90 days'`

      const [prevRow] = await tx<SleeveRow[]>`
        select * from rebalance.sleeve_days where as_of < ${s.as_of} order by as_of desc limit 1`
      const day = nextSleeveDay(prevRow ? toSleeveDay(prevRow) : null, {
        as_of: s.as_of,
        risk_on: s.risk_on,
        mix: currentMix(s),
        accounts: p.holdings.accounts,
        prices: p.prices,
        sleeveKinds,
      })
      await tx`
        insert into rebalance.sleeve_days (as_of, value_usd, cash_usd, shares, prices, risk_on, mix, twr, model, voo)
        values (${day.as_of}, ${day.value_usd}, ${day.cash_usd}, ${tx.json(day.shares)}, ${tx.json(day.prices)}, ${day.risk_on},
                ${day.mix ? tx.json(day.mix) : null}, ${day.twr}, ${day.model}, ${day.voo})
        on conflict (as_of) do update set
          value_usd = excluded.value_usd, cash_usd = excluded.cash_usd, shares = excluded.shares, prices = excluded.prices,
          risk_on = excluded.risk_on, mix = excluded.mix, twr = excluded.twr, model = excluded.model, voo = excluded.voo, created_at = now()`
    }

    const [row] = await tx<SyncStatus[]>`
      update rebalance.sync_status set
        last_ingest_at = now(),
        last_sync_ok_at = case when ${p.holdings != null} then now() else last_sync_ok_at end,
        last_sync_error = ${p.sync_error},
        last_sync_error_at = case when ${p.sync_error != null} then now() else last_sync_error_at end
      where id = 1
      returning last_ingest_at, last_sync_ok_at, last_sync_error, last_sync_error_at`
    return row!
  })
}

/** Claims a notification key. True only for the first caller, so a push is never sent twice. */
export async function claimNotice(n: { key: string; kind: string; title: string; body: string; url: string }): Promise<boolean> {
  const rows = await sql()`
    insert into rebalance.notifications (key, kind, title, body, url)
    values (${n.key}, ${n.kind}, ${n.title}, ${n.body}, ${n.url})
    on conflict (key) do nothing returning key`
  return rows.length === 1
}

export async function recordNoticeResult(key: string, devices: number, error: string | null): Promise<void> {
  await sql()`update rebalance.notifications set devices = ${devices}, error = ${error} where key = ${key}`
}

export async function recentNotices(limit = 20): Promise<SentNotice[]> {
  return sql()<SentNotice[]>`
    select key, kind, title, body, sent_at, devices, error from rebalance.notifications order by sent_at desc limit ${limit}`
}

export async function pushDevices(): Promise<PushDevice[]> {
  return sql()<PushDevice[]>`select id, endpoint, p256dh, auth from rebalance.push_subscriptions`
}

export async function countDevices(): Promise<number> {
  const [row] = await sql()<{ n: number }[]>`select count(*)::int as n from rebalance.push_subscriptions`
  return row?.n ?? 0
}

export async function upsertDevice(d: { endpoint: string; p256dh: string; auth: string; userAgent: string | null }): Promise<void> {
  await sql()`
    insert into rebalance.push_subscriptions (endpoint, p256dh, auth, user_agent)
    values (${d.endpoint}, ${d.p256dh}, ${d.auth}, ${d.userAgent})
    on conflict (endpoint) do update set p256dh = excluded.p256dh, auth = excluded.auth, user_agent = excluded.user_agent`
}

export async function removeDevice(endpoint: string): Promise<void> {
  await sql()`delete from rebalance.push_subscriptions where endpoint = ${endpoint}`
}

export async function pruneDevices(ids: string[], touched: string[]): Promise<void> {
  if (ids.length) await sql()`delete from rebalance.push_subscriptions where id in ${sql()(ids)}`
  if (touched.length) await sql()`update rebalance.push_subscriptions set last_used_at = now() where id in ${sql()(touched)}`
}

/** Growth ledger, oldest first. */
export async function sleeveDays(limit = 400): Promise<SleeveDay[]> {
  const rows = await sql()<SleeveRow[]>`
    select as_of, value_usd, cash_usd, shares, prices, risk_on, mix, twr, model, voo
    from (select * from rebalance.sleeve_days order by as_of desc limit ${limit}) recent order by as_of`
  return rows.map(toSleeveDay)
}

export type TradeMark = { account: string; step: number; done_at: Date }

export async function tradeMarks(planKey: string): Promise<TradeMark[]> {
  return sql()<TradeMark[]>`select account, step, done_at from rebalance.trade_marks where plan_key = ${planKey}`
}

export async function setTradeMark(planKey: string, account: string, step: number, done: boolean): Promise<void> {
  if (done) {
    await sql()`
      insert into rebalance.trade_marks (plan_key, account, step) values (${planKey}, ${account}, ${step})
      on conflict do nothing`
  } else {
    await sql()`delete from rebalance.trade_marks where plan_key = ${planKey} and account = ${account} and step = ${step}`
  }
}

/** Stores a live check: the quote (if any) and fresh holdings. Never touches the signal or the ledger. */
export async function saveLive(p: LivePayload): Promise<void> {
  await sql().begin(async (tx) => {
    if (p.live) {
      const l = p.live
      await tx`
        insert into rebalance.live_quote (id, received_at, quote_at, spy, line, prices, preview)
        values (1, now(), ${l.at}, ${l.spy}, ${l.line}, ${tx.json(l.prices)}, ${l.preview ? tx.json(l.preview) : null})
        on conflict (id) do update set
          received_at = now(), quote_at = excluded.quote_at, spy = excluded.spy, line = excluded.line,
          prices = excluded.prices, preview = excluded.preview`
    }
    if (p.holdings) {
      await tx`
        insert into rebalance.holdings (synced_at, source, accounts)
        values (${p.holdings.synced_at}, ${p.holdings.source}, ${tx.json(p.holdings.accounts)})`
    }
    await tx`
      update rebalance.sync_status set
        last_sync_ok_at = case when ${p.holdings != null} then now() else last_sync_ok_at end,
        last_sync_error = ${p.sync_error},
        last_sync_error_at = case when ${p.sync_error != null} then now() else last_sync_error_at end
      where id = 1`
  })
}

export async function latestLive(): Promise<StoredLive | null> {
  const [row] = await sql()<StoredLive[]>`
    select received_at, quote_at, spy, line, prices, preview from rebalance.live_quote where id = 1`
  return row ?? null
}

/** Claims a manual sync slot: true at most once per `seconds`, even with two taps at once. */
export async function claimManualSync(seconds: number): Promise<boolean> {
  const rows = await sql()`
    update rebalance.sync_status set last_manual_sync_at = now()
    where id = 1 and (last_manual_sync_at is null or last_manual_sync_at < now() - make_interval(secs => ${seconds}))
    returning id`
  return rows.length === 1
}
