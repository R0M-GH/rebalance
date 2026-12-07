import type { Account, Signal } from './ingest/schema'
import { bucketOf, currentMix, isLeveraged, isSleeveTicker, mixEntries, type Mix } from './mix'

/**
 * Turns the market signal + synced holdings into the exact trades to place.
 * Pure: everything it needs is passed in, so it is tested without a database.
 *
 * The sleeve is the rule's money inside the sleeve accounts (Roth by default): the leveraged S&P
 * funds, the 1x S&P funds, T-bill funds (SGOV) and idle cash. Idle cash goes into the mix; the
 * downtrend tier's "cash" half is SGOV, which earns the T-bill rate.
 * Nothing else in those accounts (e.g. QLD, SMH) is ever touched.
 *
 * Each account is brought to the target mix on its own. Between switches the mix drifts (UPRO
 * moves 3x as fast as VOO); that's left alone unless a fund strays more than DRIFT_BAND from its
 * target weight, so the plan doesn't nag about small moves.
 */

export { isSleeveTicker } from './mix'

/** Ignore dust below this when deciding whether a trade is still to do. */
export const MIN_TRADE_USD = 25
/** Idle cash below this is left alone (dividends, rounding). */
export const MIN_CASH_USD = 50
/** Rebalance between switches only once a fund's share is this far (0..1) from its target. */
export const DRIFT_BAND = 0.15

/** For a buy, `cashUsd` is the part paid from cash already in the account (the rest is from sales). */
export type Step = { action: 'sell' | 'buy'; ticker: string; usd: number; shares: number | null; all: boolean; cashUsd?: number }
export type AccountSteps = { account: string; steps: Step[] }

/** `flip`: the holdings are on the other side of the rule. `drift`: right funds, weights strayed. */
export type SwitchReason = 'flip' | 'drift'

export type Plan =
  | { status: 'aligned'; mix: Mix; sleeveUsd: number; leveragedPct: number }
  | { status: 'switch'; reason: SwitchReason; mix: Mix; sleeveUsd: number; leveragedPct: number; accounts: AccountSteps[]; moveUsd: number }
  /** Positions already match; only idle cash to put in. */
  | { status: 'invest'; mix: Mix; sleeveUsd: number; leveragedPct: number; accounts: AccountSteps[]; cashUsd: number }
  | { status: 'unknown'; mix: Mix }

type Holding = { ticker: string; shares: number; usd: number }
type AccountPlan = { steps: Step[]; sellUsd: number; cash: number; reason: SwitchReason | null }

function positionValue(p: Account['positions'][number], prices: Record<string, number>): number {
  if (p.value_usd != null) return p.value_usd
  const px = prices[p.ticker]
  return px ? p.shares * px : 0
}

const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0)
const idleCash = (a: Account) => (a.cash_usd != null && a.cash_usd >= MIN_CASH_USD ? a.cash_usd : 0)
const sharesFor = (usd: number, px: number | undefined) => (px ? usd / px : null)

/** Why this account needs a rebalance, or null if it's fine as it is. */
function rebalanceReason(held: Holding[], mix: Mix): SwitchReason | null {
  const total = sum(held.map((h) => h.usd))
  if (total < MIN_TRADE_USD) return null
  const byBucket = new Map<string, number>()
  for (const h of held) byBucket.set(bucketOf(h.ticker), (byBucket.get(bucketOf(h.ticker)) ?? 0) + h.usd)
  const hasForeign = [...byBucket].some(([b, usd]) => !(b in mix) && usd >= MIN_TRADE_USD)
  // A fund counts as missing only if the shortfall is big enough to trade; otherwise a tiny account
  // would be told to switch with nothing it could actually buy.
  const missing = Object.entries(mix).some(([b, w]) => {
    const held = byBucket.get(b) ?? 0
    return held < MIN_TRADE_USD && w * total - held >= MIN_TRADE_USD
  })
  if (hasForeign || missing) {
    // Holding a fund the mix doesn't have, or lacking one it does. A flip unless it's only a small
    // leftover next to an otherwise-correct mix, which is drift.
    const offUsd = sum([...byBucket].filter(([b]) => !(b in mix)).map(([, usd]) => usd))
    const isMostlyRight = !missing && offUsd / total <= DRIFT_BAND
    return isMostlyRight ? 'drift' : 'flip'
  }
  const strayed = Object.entries(mix).some(([b, w]) => Math.abs((byBucket.get(b) ?? 0) / total - w) > DRIFT_BAND)
  return strayed ? 'drift' : null
}

/** Sells that bring each fund down to its target, largest positions first. */
function sellsToward(held: Holding[], desired: Map<string, number>): Step[] {
  const steps: Step[] = []
  const buckets = [...new Set(held.map((h) => bucketOf(h.ticker)))]
  // Funds outside the mix first, so the sale money is there for the buys.
  buckets.sort((a, b) => Number(desired.has(a)) - Number(desired.has(b)))
  for (const b of buckets) {
    const positions = held.filter((h) => bucketOf(h.ticker) === b).sort((x, y) => y.usd - x.usd)
    let excess = sum(positions.map((h) => h.usd)) - (desired.get(b) ?? 0)
    if (excess < MIN_TRADE_USD) continue
    for (const h of positions) {
      if (excess < MIN_TRADE_USD) break
      // "Sell all" only when the whole position goes (to the cent, give or take); a fund that stays
      // in the mix keeps its target share.
      const usd = Math.min(excess, h.usd)
      const isAll = usd >= h.usd - 0.5
      steps.push({ action: 'sell', ticker: h.ticker, usd, shares: isAll ? h.shares : (h.shares * usd) / h.usd, all: isAll })
      excess -= usd
    }
  }
  return steps
}

/** Buys that spend `budget` across the funds below target, split in proportion to how far below. */
function buysWith(budget: number, cash: number, gaps: [string, number][], prices: Record<string, number>): Step[] {
  const totalGap = sum(gaps.map(([, g]) => g))
  if (budget < 1 || totalGap <= 0) return []
  return gaps
    .map(([ticker, gap]) => {
      const usd = (budget * gap) / totalGap
      return { action: 'buy', ticker, usd, shares: sharesFor(usd, prices[ticker]), all: false, cashUsd: (cash * gap) / totalGap } as Step
    })
    .filter((s) => s.usd >= 1)
}

function planAccount(a: Account, mix: Mix, prices: Record<string, number>): AccountPlan {
  const held: Holding[] = a.positions
    .filter((p) => isSleeveTicker(p.ticker))
    .map((p) => ({ ticker: p.ticker, shares: p.shares, usd: positionValue(p, prices) }))
  const cash = idleCash(a)
  const reason = rebalanceReason(held, mix)

  if (reason) {
    const total = sum(held.map((h) => h.usd)) + cash
    const desired = new Map(Object.entries(mix).map(([b, w]) => [b, w * total]))
    const sells = sellsToward(held, desired)
    const sellUsd = sum(sells.map((s) => s.usd))
    const heldIn = (b: string) => sum(held.filter((h) => bucketOf(h.ticker) === b).map((h) => h.usd))
    const gaps = mixEntries(mix)
      .map(([b]) => [b, desired.get(b)! - heldIn(b)] as [string, number])
      .filter(([, g]) => g > 0)
    const steps = [...sells, ...buysWith(sellUsd + cash, cash, gaps, prices)]
    if (sells.length > 0) return { steps, sellUsd, cash, reason }
    // Nothing big enough to sell: at most this is putting cash in, which is not a switch.
    return { steps, sellUsd: 0, cash: steps.length ? cash : 0, reason: null }
  }
  // Right funds, roughly right weights: idle cash goes in at the target weights.
  const steps = buysWith(cash, cash, mixEntries(mix), prices)
  return { steps, sellUsd: 0, cash: steps.length ? cash : 0, reason: null }
}

export function buildPlan(
  signal: Pick<Signal, 'risk_on' | 'mix_on' | 'mix_off' | 'mix_mid' | 'mix' | 'tier'>,
  accounts: Account[] | null,
  prices: Record<string, number>,
  sleeveKinds: string[]
): Plan {
  const mix = currentMix(signal)
  const sleeveAccounts = (accounts ?? []).filter((a) => sleeveKinds.includes(a.kind))
  const positions = sleeveAccounts.flatMap((a) => a.positions.filter((p) => isSleeveTicker(p.ticker)))
  const totalCash = sum(sleeveAccounts.map(idleCash))
  if (positions.length === 0 && totalCash === 0) return { status: 'unknown', mix }
  // A holding we can't value would be planned as if it weren't there (e.g. UPRO bought again).
  if (positions.some((p) => p.value_usd == null && !prices[p.ticker])) return { status: 'unknown', mix }

  const sleeveUsd = sum(positions.map((p) => positionValue(p, prices)))
  const leveragedUsd = sum(positions.filter((p) => isLeveraged(p.ticker)).map((p) => positionValue(p, prices)))
  const leveragedPct = sleeveUsd > 0 ? (leveragedUsd / sleeveUsd) * 100 : 0

  const planned = sleeveAccounts.map((a) => ({ account: a.name, ...planAccount(a, mix, prices) }))
  const accountsOut: AccountSteps[] = planned.filter((p) => p.steps.length > 0).map(({ account, steps }) => ({ account, steps }))
  const reasons = planned.map((p) => p.reason).filter((r): r is SwitchReason => r != null)

  if (reasons.length === 0) {
    if (accountsOut.length === 0) return { status: 'aligned', mix, sleeveUsd, leveragedPct }
    return { status: 'invest', mix, sleeveUsd, leveragedPct, accounts: accountsOut, cashUsd: sum(planned.map((p) => p.cash)) }
  }
  const reason: SwitchReason = reasons.includes('flip') ? 'flip' : 'drift'
  const moveUsd = sum(planned.map((p) => p.sellUsd))
  return { status: 'switch', reason, mix, sleeveUsd, leveragedPct, accounts: accountsOut, moveUsd }
}

export const usd = (n: number) =>
  n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

export const shares = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(3).replace(/\.?0+$/, ''))

/** One line per account, e.g. "Roth IRA: sell ~12.5 VOO (~$8,500), then buy ~$8,500 UPRO". */
export function describeSteps(accounts: AccountSteps[]): string[] {
  return accounts.map(({ account, steps }) => {
    const parts = steps.map((s) => {
      if (s.action === 'buy') return `buy ~${usd(s.usd)} ${s.ticker}${s.cashUsd && s.cashUsd >= 1 ? ` (incl. ${usd(s.cashUsd)} cash)` : ''}`
      const count = s.shares != null ? shares(s.shares) + ' ' : ''
      return s.all ? `sell all ${count}${s.ticker} (~${usd(s.usd)})` : `sell ~${count}${s.ticker} (~${usd(s.usd)})`
    })
    return `${account}: ${parts.join(', then ')}`
  })
}
