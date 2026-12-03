import type { Account, Signal } from './ingest/schema'

/**
 * Turns the market signal + synced holdings into the exact trades to place.
 * Pure: everything it needs is passed in, so it is tested without a database.
 *
 * The sleeve is the SSO-or-S&P money inside the sleeve accounts (Roth by default).
 * Nothing else in those accounts is ever touched.
 */

export const LEVERAGED = 'SSO'
export const UNLEVERED = 'VOO'
/** 1x S&P funds that count as the "off" side of the sleeve. */
export const UNLEVERED_EQUIVALENTS = new Set(['VOO', 'SPY', 'IVV', 'SPLG', 'SPYM'])
/** Ignore dust below this when deciding whether a switch is still to do. */
export const MIN_TRADE_USD = 25

export type Step = { action: 'sell' | 'buy'; ticker: string; usd: number; shares: number | null; all: boolean }
export type AccountSteps = { account: string; steps: Step[] }

export type Plan =
  | { status: 'aligned'; target: string; sleeveUsd: number; leveragedPct: number }
  | { status: 'switch'; target: string; sleeveUsd: number; leveragedPct: number; accounts: AccountSteps[]; moveUsd: number }
  | { status: 'unknown'; target: string }

function positionValue(p: Account['positions'][number], prices: Record<string, number>): number {
  if (p.value_usd != null) return p.value_usd
  const px = prices[p.ticker]
  return px ? p.shares * px : 0
}

const isSleeveTicker = (t: string) => t === LEVERAGED || UNLEVERED_EQUIVALENTS.has(t)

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
  if (sleevePositions.length === 0) return { status: 'unknown', target }

  const sleeveUsd = sleevePositions.reduce((s, x) => s + x.usd, 0)
  const leveragedUsd = sleevePositions.filter((x) => x.p.ticker === LEVERAGED).reduce((s, x) => s + x.usd, 0)
  const leveragedPct = sleeveUsd > 0 ? (leveragedUsd / sleeveUsd) * 100 : 0
  const isWrongSide = (t: string) => (signal.risk_on ? UNLEVERED_EQUIVALENTS.has(t) : t === LEVERAGED)
  const wrong = sleevePositions.filter((x) => isWrongSide(x.p.ticker) && x.usd >= MIN_TRADE_USD)
  if (wrong.length === 0) return { status: 'aligned', target, sleeveUsd, leveragedPct }

  const byAccount = new Map<string, Step[]>()
  for (const { account, p, usd } of wrong) {
    const steps = byAccount.get(account) ?? []
    steps.push({ action: 'sell', ticker: p.ticker, usd, shares: p.shares, all: true })
    byAccount.set(account, steps)
  }
  for (const [account, steps] of byAccount) {
    const proceeds = steps.reduce((s, x) => s + x.usd, 0)
    const px = prices[target]
    steps.push({ action: 'buy', ticker: target, usd: proceeds, shares: px ? proceeds / px : null, all: false })
  }
  const accountsOut = [...byAccount].map(([account, steps]) => ({ account, steps }))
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
        : `buy ~${usd(s.usd)} ${s.ticker}`
    )
    return `${account}: ${parts.join(', then ')}`
  })
}
