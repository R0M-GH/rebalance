import { describe, expect, test } from 'vitest'
import type { Account } from './ingest/schema'
import { nextSleeveDay, type SleeveDay } from './ledger'
import type { Mix } from './mix'

const roth = (positions: [string, number][], cash: number): Account => ({
  name: 'Roth IRA',
  kind: 'roth',
  cash_usd: cash,
  positions: positions.map(([ticker, shares]) => ({ ticker, shares, value_usd: null, cost_basis_usd: null })),
})
const individual: Account = { name: 'Individual', kind: 'individual', cash_usd: 9999, positions: [{ ticker: 'SSO', shares: 500, value_usd: null, cost_basis_usd: null }] }

const day = (
  as_of: string,
  accounts: Account[],
  prices: Record<string, number>,
  risk_on = true,
  prev: SleeveDay | null = null,
  mix: Mix = risk_on ? { SSO: 1 } : { VOO: 1 }
) => nextSleeveDay(prev, { as_of, risk_on, mix, accounts, prices, sleeveKinds: ['roth'] })

describe('nextSleeveDay', () => {
  test('first day starts every index at 1 and counts only the sleeve (fund + Roth cash)', () => {
    const d = day('2026-12-01', [roth([['SSO', 10], ['QLD', 5]], 100), individual], { SSO: 50, VOO: 600 })
    expect(d).toMatchObject({ value_usd: 600, cash_usd: 100, shares: { SSO: 10 }, twr: 1, model: 1, voo: 1 })
  })

  test('growth follows the held fund; a deposit is not counted as growth', () => {
    const d1 = day('2026-12-01', [roth([['SSO', 10]], 0)], { SSO: 50, VOO: 600 })
    // SSO +10%, VOO +5%, and $1,000 was deposited as cash.
    const d2 = day('2026-12-02', [roth([['SSO', 10]], 1000)], { SSO: 55, VOO: 630 }, true, d1)
    expect(d2.twr).toBeCloseTo(1.1)
    expect(d2.model).toBeCloseTo(1.1) // rule held SSO yesterday
    expect(d2.voo).toBeCloseTo(1.05)
    expect(d2.value_usd).toBe(1550)
  })

  test('idle cash drags the real return; the model is always fully invested', () => {
    const d1 = day('2026-12-01', [roth([['SSO', 10]], 500)], { SSO: 50, VOO: 600 })
    const d2 = day('2026-12-02', [roth([['SSO', 10]], 500)], { SSO: 55, VOO: 600 }, true, d1)
    expect(d2.twr).toBeCloseTo((550 + 500) / 1000)
    expect(d2.model).toBeCloseTo(1.1)
  })

  test('a switch trade is not growth: today values yesterday’s shares at today’s prices', () => {
    const d1 = day('2026-12-01', [roth([['SSO', 10]], 0)], { SSO: 50, VOO: 500 }, false)
    // Sold SSO, bought VOO during the day; SSO closed flat, VOO closed +2%.
    const d2 = day('2026-12-02', [roth([['VOO', 1]], 0)], { SSO: 50, VOO: 510 }, false, d1)
    expect(d2.twr).toBeCloseTo(1)
    expect(d2.model).toBeCloseTo(1.02) // rule held VOO yesterday
  })

  test('a missing price today falls back to yesterday’s price instead of zeroing the value', () => {
    const d1 = day('2026-12-01', [roth([['SPY', 2]], 0)], { SPY: 700, SSO: 50, VOO: 600 })
    const d2 = day('2026-12-02', [roth([['SPY', 2]], 0)], { SSO: 50, VOO: 600 }, true, d1)
    expect(d2.twr).toBeCloseTo(1)
  })

  test('the model follows the 2.5x mix held yesterday', () => {
    const mix = { UPRO: 0.75, VOO: 0.25 }
    const d1 = day('2026-12-01', [roth([['UPRO', 75], ['VOO', 0.5]], 0)], { UPRO: 100, VOO: 500 }, true, null, mix)
    // UPRO +3%, VOO +1%: 0.75 * 1.03 + 0.25 * 1.01 = 1.025
    const d2 = day('2026-12-02', [roth([['UPRO', 75], ['VOO', 0.5]], 0)], { UPRO: 103, VOO: 505 }, true, d1, mix)
    expect(d1.mix).toEqual(mix)
    expect(d2.model).toBeCloseTo(1.025)
  })

  test('rows from before mixes (mix null) still model the old single fund', () => {
    const d1 = { ...day('2026-12-01', [roth([['SSO', 10]], 0)], { SSO: 50, VOO: 600 }), mix: null }
    const d2 = day('2026-12-02', [roth([['SSO', 10]], 0)], { SSO: 55, VOO: 600 }, true, d1)
    expect(d2.model).toBeCloseTo(1.1)
  })
})
