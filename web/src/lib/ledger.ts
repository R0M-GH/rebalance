import type { Account } from './ingest/schema'
import { DEFAULT_MIX_OFF, isSleeveTicker, LEGACY_MIX_ON, type Mix, UNLEVERED } from './mix'

/**
 * Account growth for the Roth's S&P money (sleeve fund + idle cash), one row per market day.
 * Pure: the ingest route passes yesterday's row and today's holdings and prices.
 *
 * Three chained indexes, all 1.0 on the first day:
 *   twr   - the real sleeve, time-weighted: each day values YESTERDAY's shares and cash at TODAY's
 *           prices, so deposits, withdrawals and trades don't count as growth.
 *   model - Rule F with perfect execution: the mix the rule held yesterday, close to close.
 *   voo   - just holding VOO.
 * Idle cash earns nothing, so holding cash shows up honestly as a drag on `twr`.
 */

export type SleeveDay = {
  as_of: string
  value_usd: number
  cash_usd: number
  shares: Record<string, number>
  prices: Record<string, number>
  risk_on: boolean
  /** The mix the rule held that day; null on rows from the single-fund rule (SSO / VOO). */
  mix: Mix | null
  twr: number
  model: number
  voo: number
}

export type LedgerInput = {
  as_of: string
  risk_on: boolean
  mix: Mix
  accounts: Account[]
  prices: Record<string, number>
  sleeveKinds: string[]
}

function sleeveOf(accounts: Account[], sleeveKinds: string[]) {
  const shares: Record<string, number> = {}
  let cash = 0
  for (const a of accounts) {
    if (!sleeveKinds.includes(a.kind)) continue
    cash += a.cash_usd ?? 0
    for (const p of a.positions) {
      if (isSleeveTicker(p.ticker)) shares[p.ticker] = (shares[p.ticker] ?? 0) + p.shares
    }
  }
  return { shares, cash }
}

/** Value of a share map at the given prices; falls back to `fallback` prices for any ticker missing today. */
function valueAt(shares: Record<string, number>, prices: Record<string, number>, fallback: Record<string, number> = {}): number {
  return Object.entries(shares).reduce((sum, [t, n]) => sum + n * (prices[t] ?? fallback[t] ?? 0), 0)
}

function ratio(now: number | undefined, before: number | undefined): number {
  return now != null && before != null && before > 0 ? now / before : 1
}

export function nextSleeveDay(prev: SleeveDay | null, input: LedgerInput): SleeveDay {
  const { shares, cash } = sleeveOf(input.accounts, input.sleeveKinds)
  const value = valueAt(shares, input.prices) + cash
  const base = { as_of: input.as_of, value_usd: value, cash_usd: cash, shares, prices: input.prices, risk_on: input.risk_on, mix: input.mix }
  if (!prev) return { ...base, twr: 1, model: 1, voo: 1 }

  const prevAtToday = valueAt(prev.shares, input.prices, prev.prices) + prev.cash_usd
  const step = prev.value_usd > 0 ? prevAtToday / prev.value_usd : 1
  const held = prev.mix ?? (prev.risk_on ? LEGACY_MIX_ON : DEFAULT_MIX_OFF)
  // Weights reset daily: close enough for a one-day step, and drift-free for a reference line.
  const modelStep = Object.entries(held).reduce((s, [t, w]) => s + w * ratio(input.prices[t], prev.prices[t]), 0)
  return {
    ...base,
    twr: prev.twr * step,
    model: prev.model * modelStep,
    voo: prev.voo * ratio(input.prices[UNLEVERED], prev.prices[UNLEVERED]),
  }
}
