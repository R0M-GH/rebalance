import type { Account, Signal } from './ingest/schema'

/**
 * Turns the market signal + synced holdings into the exact trades to place.
 * Pure: everything it needs is passed in, so it is tested without a database.
 *
 * The sleeve is the SSO-or-S&P money inside the sleeve accounts (Roth by default), plus their
 * idle cash: Rule F is never in cash, so cash goes into the current fund. Nothing else in those
 * accounts (e.g. QLD, SMH) is ever touched.
 */

export const LEVERAGED = 'SSO'
export const UNLEVERED = 'VOO'
/** 1x S&P funds that count as the "off" side of the sleeve. */
export const UNLEVERED_EQUIVALENTS = new Set(['VOO', 'SPY', 'IVV', 'SPLG', 'SPYM'])
/** Ignore dust below this when deciding whether a switch is still to do. */
export const MIN_TRADE_USD = 25
/** Idle cash below this is left alone (dividends, rounding). */
export const MIN_CASH_USD = 50

/** For a buy, `cashUsd` is the part paid from cash already in the account (the rest is the sale). */
export type Step = { action: 'sell' | 'buy'; ticker: string; usd: number; shares: number | null; all: boolean; cashUsd?: number }
export type AccountSteps = { account: string; steps: Step[] }

export type Plan =
  | { status: 'aligned'; target: string; sleeveUsd: number; leveragedPct: number }
  | { status: 'switch'; target: string; sleeveUsd: number; leveragedPct: number; accounts: AccountSteps[]; moveUsd: number }
  /** Positions already match; only idle cash to put in. */
  | { status: 'invest'; target: string; sleeveUsd: number; leveragedPct: number; accounts: AccountSteps[]; cashUsd: number }
  | { status: 'unknown'; target: string }

function positionValue(p: Account['positions'][number], prices: Record<string, number>): number {
  if (p.value_usd != null) return p.value_usd
  const px = prices[p.ticker]
  return px ? p.shares * px : 0
}

export const isSleeveTicker = (t: string): boolean => t === LEVERAGED || UNLEVERED_EQUIVALENTS.has(t)

export function buildPlan(
  signal: Pick<Signal, 'risk_on'>,
  accounts: Account[] | null,
  prices: Record<string, number>,
  sleeveKinds: string[]
): Plan {
  const target = signal.risk_on ? LEVERAGED : UNLEVERED
  const sleeveAccounts = (accounts ?? []).filter((a) => sleeveKinds.includes(a.kind))
  const sleevePositions = sleeveAccounts.flatMap((a) =>
    a.positions.filter((p) => isSleeveTicker(p.ticker)).map((p) => ({ account: a.name, p, usd: positionValue(p, prices) }))
  )
  const idleCash = (a: Account) => (a.cash_usd != null && a.cash_usd >= MIN_CASH_USD ? a.cash_usd : 0)
  const totalCash = sleeveAccounts.reduce((s, a) => s + idleCash(a), 0)
  if (sleevePositions.length === 0 && totalCash === 0) return { status: 'unknown', target }

  const sleeveUsd = sleevePositions.reduce((s, x) => s + x.usd, 0)
  const leveragedUsd = sleevePositions.filter((x) => x.p.ticker === LEVERAGED).reduce((s, x) => s + x.usd, 0)
  const leveragedPct = sleeveUsd > 0 ? (leveragedUsd / sleeveUsd) * 100 : 0
  const isWrongSide = (t: string) => (signal.risk_on ? UNLEVERED_EQUIVALENTS.has(t) : t === LEVERAGED)
  const wrong = sleevePositions.filter((x) => isWrongSide(x.p.ticker) && x.usd >= MIN_TRADE_USD)
  if (wrong.length === 0 && totalCash === 0) return { status: 'aligned', target, sleeveUsd, leveragedPct }

  const px = prices[target]
  const accountsOut: AccountSteps[] = sleeveAccounts.flatMap((a) => {
    const sells: Step[] = wrong
      .filter((x) => x.account === a.name)
      .map(({ p, usd }) => ({ action: 'sell', ticker: p.ticker, usd, shares: p.shares, all: true }))
    const cash = idleCash(a)
    if (sells.length === 0 && cash === 0) return []
    const spend = sells.reduce((s, x) => s + x.usd, 0) + cash
    const buy: Step = { action: 'buy', ticker: target, usd: spend, shares: px ? spend / px : null, all: false, cashUsd: cash }
    return [{ account: a.name, steps: [...sells, buy] }]
  })
  if (wrong.length === 0) return { status: 'invest', target, sleeveUsd, leveragedPct, accounts: accountsOut, cashUsd: totalCash }
  const moveUsd = wrong.reduce((s, x) => s + x.usd, 0)
  return { status: 'switch', target, sleeveUsd, leveragedPct, accounts: accountsOut, moveUsd }
}

export const usd = (n: number) =>
  n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

export const shares = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(3).replace(/0+$/, ''))

/** One line per account, e.g. "Roth IRA: sell all 121.978 SSO (~$7,800), buy ~$7,800 VOO". */
export function describeSteps(accounts: AccountSteps[]): string[] {
  return accounts.map(({ account, steps }) => {
    const parts = steps.map((s) =>
      s.action === 'sell'
        ? `sell all ${s.shares != null ? shares(s.shares) + ' ' : ''}${s.ticker} (~${usd(s.usd)})`
        : `buy ~${usd(s.usd)} ${s.ticker}${s.cashUsd ? ` (incl. ${usd(s.cashUsd)} cash)` : ''}`
    )
    return `${account}: ${parts.join(', then ')}`
  })
}
